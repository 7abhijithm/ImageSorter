"""Desktop front end for the original ImageSorter engine."""
import codecs, csv, os, re, sys, threading
from pathlib import Path
from PySide6.QtCore import Qt, QProcess, QProcessEnvironment, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (QApplication,QWidget,QVBoxLayout,QHBoxLayout,QFormLayout,QLineEdit,QPushButton,QComboBox,QCheckBox,QSpinBox,QDoubleSpinBox,QPlainTextEdit,QLabel,QFileDialog,QMessageBox,QTableWidget,QTableWidgetItem,QSplitter,QProgressBar)
from app_version import __version__
from file_operations import BatchResult, run_batch, undo_batch
from comparison_dialog import ComparisonDialog
from image_quality import display_path, read_preview
ROOT=Path(__file__).resolve().parent


class OperationThread(QThread):
    progress = Signal(int, int, str)

    def __init__(self, rows, indexes, receipts, action, source_root, run, parent=None):
        super().__init__(parent)
        self.rows, self.indexes, self.receipts = rows, indexes, receipts
        self.action, self.source_root, self.run_path = action, source_root, run
        self.cancel = threading.Event()
        self.result = None

    def run(self):
        try:
            if self.action == 'undo':
                self.result = undo_batch(self.rows, self.receipts, self.source_root,
                                         self.run_path, self.cancel, self.progress.emit)
            else:
                self.result = run_batch(self.rows, self.indexes, self.action, self.source_root,
                                        self.run_path, self.cancel, self.progress.emit)
        except Exception as exc:
            self.result = BatchResult(self.rows, receipts=self.receipts,
                                      fatal=f'Unexpected operation error: {exc}. Check the journal.')


class Window(QWidget):
    def __init__(self):
        super().__init__(); self.setWindowTitle(f'ImageSorter {__version__}'); self.resize(1150,800)
        self.proc=QProcess(self); self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self.read); self.proc.finished.connect(self.finished); self.proc.errorOccurred.connect(self.process_error)
        self.run=None; self.buffer=''; self.rows=[]; self.decoder=codecs.getincrementaldecoder('utf-8')(errors='replace')
        self.source_root=None; self.output_root=None; self.worker=None; self.receipts=[]; self.progress_tail=''
        layout=QVBoxLayout(self); layout.addWidget(QLabel(f'ImageSorter {__version__}  |  Local image organization'))
        form=QFormLayout(); layout.addLayout(form)
        self.source=QLineEdit(); self.output=QLineEdit()
        for label,field in [('Source folder',self.source),('Output folder (optional)',self.output)]:
            line=QHBoxLayout(); line.addWidget(field); b=QPushButton('Browse'); b.clicked.connect(lambda checked=False,f=field:self.browse(f)); line.addWidget(b); form.addRow(label,line)
        self.mode=QComboBox(); self.mode.addItems(['all','duplicates','visual','person']); form.addRow('Mode',self.mode)
        self.preset=QComboBox(); self.preset.addItems(['balanced','strict','broad']); form.addRow('Matching preset',self.preset)
        self.batch=QSpinBox(); self.batch.setRange(1,64); self.batch.setValue(12); form.addRow('AI batch size',self.batch)
        self.device=QComboBox(); self.device.addItems(['auto','cpu','cuda']); form.addRow('Visual compute device',self.device)
        self.cache=QCheckBox('Reuse local duplicate fingerprints (opt-in)'); self.cache.setToolTip('Stores file paths and duplicate hashes locally, not images or face embeddings.'); form.addRow(self.cache)
        self.quality=QCheckBox('Rank duplicate groups (quality review)'); self.quality.setToolTip('Optional extra image decoding for advisory group-relative ranks; never removes images.'); form.addRow(self.quality)
        self.rec=QCheckBox('Include subfolders'); self.rec.setChecked(True); form.addRow(self.rec)
        buttons=QHBoxLayout(); layout.addLayout(buttons)
        self.start=QPushButton('Scan / preview'); self.start.clicked.connect(self.scan); buttons.addWidget(self.start)
        self.stop=QPushButton('Stop scan'); self.stop.setEnabled(False); self.stop.clicked.connect(self.stop_current); buttons.addWidget(self.stop)
        self.report=QPushButton('Open HTML report'); self.report.setEnabled(False); self.report.clicked.connect(lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.run/'review.html')))); buttons.addWidget(self.report)
        self.copy=QPushButton('Organize (Copy / Move)'); self.copy.setEnabled(False); self.copy.clicked.connect(self.apply); buttons.addWidget(self.copy)
        self.compare=QPushButton('Compare group'); self.compare.setEnabled(False); self.compare.clicked.connect(self.compare_group); buttons.addWidget(self.compare)
        self.undo=QPushButton('Undo last batch'); self.undo.setEnabled(False); self.undo.clicked.connect(self.undo_last); buttons.addWidget(self.undo)
        self.progress=QProgressBar(); self.progress.setRange(0,1); layout.addWidget(self.progress)
        self.activity=QLabel('Ready'); layout.addWidget(self.activity)
        split=QSplitter(); layout.addWidget(split,1); self.table=QTableWidget(0,6); self.table.setHorizontalHeaderLabels(['Mode','Group','Image','Match score','Status','Quality rank']); self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows); self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers); self.table.itemSelectionChanged.connect(self.preview); split.addWidget(self.table)
        self.image=QLabel('Select an image to preview'); self.image.setAlignment(Qt.AlignmentFlag.AlignCenter); self.image.setMinimumWidth(300); split.addWidget(self.image)
        self.log=QPlainTextEdit(); self.log.setReadOnly(True); self.log.setMaximumBlockCount(2000); self.log.setMaximumHeight(160); layout.addWidget(self.log)
    def browse(self,f):
        p=QFileDialog.getExistingDirectory(self,'Select folder',f.text());
        if p:f.setText(p)
    def scan(self):
        if self.worker is not None or self.proc.state()!=QProcess.ProcessState.NotRunning:
            return
        if self.receipts and QMessageBox.question(self, 'Start new scan',
                'Starting a new scan clears this session’s undo history. Continue?',
                QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:
            return
        if not self.source.text().strip() or not Path(self.source.text()).is_dir(): QMessageBox.warning(self,'Source','Choose an existing source folder.'); return
        self.source_root=Path(self.source.text()).resolve()
        self.output_root=Path(self.output.text()).resolve() if self.output.text().strip() else (self.source_root.parent / (self.source_root.name + '_Sorted')).resolve()
        self.receipts=[]; self.undo.setEnabled(False); self.progress_tail=''; self.activity.setText('Scanning images')
        self.run=None; self.buffer=''; self.rows=[]; self.decoder.reset(); self.table.setRowCount(0); self.report.setEnabled(False); self.copy.setEnabled(False); self.compare.setEnabled(False); self.log.clear(); self.start.setEnabled(False); self.stop.setEnabled(True); self.progress.setRange(0,0)
        args=['-u',str(ROOT/'image_sorter.py'),self.source.text(),'--mode',self.mode.currentText(),'--preset',self.preset.currentText(),'--batch-size',str(self.batch.value()),'--action','preview','--device',self.device.currentText()]
        if self.cache.isChecked():args+=['--cache']
        if self.quality.isChecked():args+=['--quality']
        if self.output.text().strip():args+=['--output',self.output.text()]
        if not self.rec.isChecked():args+=['--flat']
        if getattr(sys, 'frozen', False): args=['--engine']+args[2:]
        env=QProcessEnvironment.systemEnvironment(); env.insert('PYTHONIOENCODING','utf-8'); self.proc.setProcessEnvironment(env)
        self.proc.setProgram(sys.executable); self.proc.setArguments(args); self.proc.start()
    def process_error(self, error):
        self.log.appendPlainText(self.proc.errorString())
        if error == QProcess.ProcessError.FailedToStart:
            self.start.setEnabled(True); self.stop.setEnabled(False)
            self.progress.setRange(0,1); self.progress.setValue(0)
    def read(self):
        s=self.decoder.decode(bytes(self.proc.readAllStandardOutput())); self.log.appendPlainText(s.rstrip()); self.buffer+=s
        lines=(self.progress_tail+s).split('\n'); self.progress_tail=lines.pop()
        for line in lines:
            match=re.fullmatch(r'(Visual|Person|Duplicates|Quality): (\d+)/(\d+)', line.strip())
            if match:
                stage, done, total=match.groups()
                self.progress.setRange(0, int(total)); self.progress.setValue(int(done))
                self.progress.setFormat(f'{stage}: %v / %m'); self.activity.setText(f'Scanning {stage.lower()}')

    def finished(self,code,status):
        self.read(); self.buffer+=self.decoder.decode(b'',final=True); self.start.setEnabled(True); self.stop.setEnabled(False); self.progress.setRange(0,1); self.progress.setValue(int(code==0)); self.progress.setFormat('%p%')
        self.activity.setText('Scan finished' if code==0 and status==QProcess.ExitStatus.NormalExit else 'Scan stopped or failed')
        if code!=0 or status != QProcess.ExitStatus.NormalExit:return
        for line in self.buffer.splitlines():
            if line.startswith('Done. Output: '):self.run=Path(line[len('Done. Output: '):])
        if not self.run:return
        if self.run.resolve()!=self.run or self.run.parent!=self.output_root or not self.run.name.startswith('ImageSorter_Run_'):
            self.run=None; QMessageBox.warning(self,'Invalid scan output','Unexpected output folder.'); return
        try:
            with (self.run/'manifest.csv').open(encoding='utf-8-sig',newline='') as f:self.rows=list(csv.DictReader(f))
        except (OSError, csv.Error) as exc:
            QMessageBox.warning(self,'Report unavailable',str(exc)); return
        self.table.setRowCount(len(self.rows))
        for i,r in enumerate(self.rows):
            for j,k in enumerate(['mode','group','source','score','status']):self.table.setItem(i,j,QTableWidgetItem(r[k]))
            rank=r.get('quality_rank')
            quality_item=QTableWidgetItem(f"#{rank} · {r.get('quality_score','')}/100" if rank else '')
            quality_item.setToolTip(r.get('quality_note',''))
            self.table.setItem(i,5,quality_item)
        self.table.resizeColumnsToContents(); self.report.setEnabled(True); self.copy.setEnabled(any(r['status']=='planned' and r['destination'] for r in self.rows))
        if any(r['status']=='planned' and r['destination'] for r in self.rows): self.apply(prompt_all=True)
    def comparison_rows(self):
        i=self.table.currentRow()
        if i<0 or i>=len(self.rows):return []
        selected=self.rows[i]
        if selected['mode']!='duplicates' or selected['group'].startswith('_'):return []
        return [row for row in self.rows if row['mode']=='duplicates' and row['group']==selected['group']]

    def compare_group(self):
        if self.worker is not None or self.proc.state()!=QProcess.ProcessState.NotRunning:return
        group=self.comparison_rows()
        if len(group)<2:return
        dialog=ComparisonDialog(group, self.rows[self.table.currentRow()], self)
        dialog.exec()

    def preview(self):
        i=self.table.currentRow()
        self.compare.setEnabled(self.worker is None and self.proc.state()==QProcess.ProcessState.NotRunning
                                and len(self.comparison_rows())>=2)
        if i<0 or i>=len(self.rows):
            self.image.setText('Select an image to preview')
            return
        from PIL.ImageQt import ImageQt
        try:
            r=self.rows[i]
            path=display_path(r['source'],r['destination'],r['status'])
            im, _=read_preview(path,max_edge=420)
            self.image.setPixmap(QPixmap.fromImage(ImageQt(im)))
        except Exception:self.image.setText('Preview unavailable')

    def apply(self, checked=False, prompt_all=False):
        if self.worker is not None or not self.run:return
        groups={(self.rows[i.row()]['mode'],self.rows[i.row()]['group']) for i in self.table.selectionModel().selectedRows()}
        pending=[r for r in self.rows if r['destination'] and r['status']=='planned']
        if not pending: QMessageBox.information(self,'Organize','No pending matched images.');return
        if groups and not prompt_all:
            scope=QMessageBox.question(self,'Scope','Organize selected groups only? Choose No for all pending groups.',QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No|QMessageBox.StandardButton.Cancel)
            if scope==QMessageBox.StandardButton.Cancel:return
            targets=[r for r in pending if (r['mode'],r['group']) in groups] if scope==QMessageBox.StandardButton.Yes else pending
        else: targets=pending
        if not targets:return
        dialog=QMessageBox(self);dialog.setWindowTitle('Organize images');dialog.setText(f'{len(targets)} planned file placements. Choose an action or review first.')
        copy=dialog.addButton('Copy',QMessageBox.ButtonRole.AcceptRole)
        move=dialog.addButton('Move',QMessageBox.ButtonRole.DestructiveRole)
        review=dialog.addButton('Review first',QMessageBox.ButtonRole.RejectRole);dialog.setDefaultButton(review)
        sources=[os.path.normcase(str(Path(r['source']).resolve())) for r in targets]
        # A source may belong to several groups in all-mode. Never move it ambiguously.
        move.setEnabled(len(set(sources))==len(sources) and len({r['mode'] for r in targets})==1)
        if not move.isEnabled():dialog.setInformativeText('Move requires a single grouping mode with unique sources. Copy is available; or review and select groups from one mode.')
        dialog.exec(); choice=dialog.clickedButton()
        if choice not in (copy,move):return
        moving=choice==move
        if moving and QMessageBox.warning(self,'Confirm move',f'Move {len(targets)} images? Originals will be removed after verified copying.',QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
        if self.receipts and QMessageBox.question(self,'Replace undo batch',
                'Only the latest completed batch can be undone. Continue with a new transfer?',
                QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
        target_ids={id(r) for r in targets}
        indexes=[i for i, r in enumerate(self.rows) if id(r) in target_ids]
        self.start_operation('move' if moving else 'copy', indexes)

    def stop_current(self):
        if self.worker is not None:
            self.worker.cancel.set()
            self.stop.setEnabled(False)
            self.activity.setText('Stopping after the current file is safely completed...')
        elif self.proc.state()!=QProcess.ProcessState.NotRunning:
            self.proc.kill()

    def undo_last(self):
        if self.worker is not None or not self.receipts:
            return
        answer=QMessageBox.question(self,'Undo last batch',
            f'Undo up to {len(self.receipts)} verified placements? Copies go into _Undo_Archive. '
            'Moved files return to their original vacant paths. Changed files are refused.',
            QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if answer==QMessageBox.StandardButton.Yes:
            self.start_operation('undo', [])

    def start_operation(self, action, indexes):
        if self.worker is not None or self.proc.state()!=QProcess.ProcessState.NotRunning or not self.run:
            return
        total=len(self.receipts) if action=='undo' else len(indexes)
        if not total:return
        self.copy.setEnabled(False); self.start.setEnabled(False); self.report.setEnabled(False); self.undo.setEnabled(False); self.compare.setEnabled(False)
        self.stop.setText('Stop after file'); self.stop.setEnabled(True)
        self.progress.setRange(0,total); self.progress.setValue(0); self.progress.setFormat('%v / %m files')
        self.activity.setText(f'{action.title()} in progress')
        self.worker=OperationThread(self.rows, indexes, self.receipts, action, self.source_root, self.run, self)
        self.worker.progress.connect(self.operation_progress)
        self.worker.finished.connect(self.operation_finished)
        self.worker.start()

    def operation_progress(self, done, total, filename):
        self.progress.setRange(0,total); self.progress.setValue(done)
        self.activity.setText(f'{done} / {total}: {filename}')

    def operation_finished(self):
        worker=self.worker
        if worker is None:return
        result=worker.result; action=worker.action
        self.worker=None; worker.deleteLater()
        if result is not None:
            self.rows=result.rows
            if action=='undo' or result.completed:
                self.receipts=result.receipts
            for i,r in enumerate(self.rows):
                item=self.table.item(i,4)
                if item is not None:item.setText(r['status'])
            self.progress.setValue(result.attempted)
            summary=f'{result.completed} of {result.total} placements completed.'
            if result.stopped:summary+=' Stopped after the last completed file.'
            if result.errors:
                summary+=f' {len(result.errors)} refused or failed. See the log and journal.'
                for error in result.errors:self.log.appendPlainText(error)
            if result.fatal:
                summary+=' '+result.fatal
                self.log.appendPlainText(result.fatal)
            self.activity.setText(summary)
            self.preview()
        else:
            summary='Operation ended without a result. Inspect operation_journal.jsonl.'
            self.activity.setText(summary)
        self.stop.setEnabled(False); self.stop.setText('Stop scan')
        self.start.setEnabled(True); self.report.setEnabled(self.run is not None)
        self.copy.setEnabled(any(r['status']=='planned' and r['destination'] for r in self.rows))
        self.undo.setEnabled(bool(self.receipts))
        if result is None or result.fatal or result.errors:
            QMessageBox.warning(self,'Operation result',summary)
        else:
            QMessageBox.information(self,'Operation result',summary)

    def closeEvent(self,e):
        if self.worker is not None:
            self.stop_current()
            QMessageBox.information(self,'Please wait','Finishing the current file and journal before closing.')
            e.ignore()
            return
        if self.receipts and QMessageBox.question(self,'Close ImageSorter',
                'Closing clears this session’s automatic undo history. Continue?',
                QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:
            e.ignore(); return
        if self.proc.state()!=QProcess.ProcessState.NotRunning:self.proc.kill();self.proc.waitForFinished(3000)
        e.accept()
if __name__=='__main__':
    if len(sys.argv) > 1 and sys.argv[1] == '--engine':
        del sys.argv[1]
        if sys.stdout:
            sys.stdout.reconfigure(encoding='utf-8',line_buffering=True)
        if sys.stderr:
            sys.stderr.reconfigure(encoding='utf-8',line_buffering=True)
        from image_sorter import main
        main()
        sys.exit(0)
    app=QApplication(sys.argv); app.setStyle('Fusion'); w=Window();w.show();sys.exit(app.exec())
