"""Desktop front end for the original ImageSorter engine."""
import csv, os, sys, json
from pathlib import Path
from PySide6.QtCore import Qt, QProcess, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (QApplication,QWidget,QVBoxLayout,QHBoxLayout,QFormLayout,QLineEdit,QPushButton,QComboBox,QCheckBox,QSpinBox,QDoubleSpinBox,QPlainTextEdit,QLabel,QFileDialog,QMessageBox,QTableWidget,QTableWidgetItem,QSplitter,QProgressBar)
ROOT=Path(__file__).resolve().parent
class Window(QWidget):
    def __init__(self):
        super().__init__(); self.setWindowTitle('ImageSorter 2.1'); self.resize(1150,800)
        self.proc=QProcess(self); self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self.read); self.proc.finished.connect(self.finished); self.proc.errorOccurred.connect(self.process_error)
        self.run=None; self.buffer=''; self.rows=[]
        layout=QVBoxLayout(self); layout.addWidget(QLabel('ImageSorter 2.1  |  Local image organization'))
        form=QFormLayout(); layout.addLayout(form)
        self.source=QLineEdit(); self.output=QLineEdit()
        for label,field in [('Source folder',self.source),('Output folder (optional)',self.output)]:
            line=QHBoxLayout(); line.addWidget(field); b=QPushButton('Browse'); b.clicked.connect(lambda checked=False,f=field:self.browse(f)); line.addWidget(b); form.addRow(label,line)
        self.mode=QComboBox(); self.mode.addItems(['all','duplicates','visual','person']); form.addRow('Mode',self.mode)
        self.preset=QComboBox(); self.preset.addItems(['balanced','strict','broad']); form.addRow('Matching preset',self.preset)
        self.batch=QSpinBox(); self.batch.setRange(1,64); self.batch.setValue(12); form.addRow('AI batch size',self.batch)
        self.rec=QCheckBox('Include subfolders'); self.rec.setChecked(True); form.addRow(self.rec)
        buttons=QHBoxLayout(); layout.addLayout(buttons)
        self.start=QPushButton('Scan / preview'); self.start.clicked.connect(self.scan); buttons.addWidget(self.start)
        self.stop=QPushButton('Stop scan'); self.stop.setEnabled(False); self.stop.clicked.connect(self.proc.kill); buttons.addWidget(self.stop)
        self.report=QPushButton('Open HTML report'); self.report.setEnabled(False); self.report.clicked.connect(lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.run/'review.html')))); buttons.addWidget(self.report)
        self.copy=QPushButton('Organize (Copy / Move)'); self.copy.setEnabled(False); self.copy.clicked.connect(self.apply); buttons.addWidget(self.copy)
        self.progress=QProgressBar(); self.progress.setRange(0,1); layout.addWidget(self.progress)
        split=QSplitter(); layout.addWidget(split,1); self.table=QTableWidget(0,5); self.table.setHorizontalHeaderLabels(['Mode','Group','Image','Score','Status']); self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows); self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers); self.table.itemSelectionChanged.connect(self.preview); split.addWidget(self.table)
        self.image=QLabel('Select an image to preview'); self.image.setAlignment(Qt.AlignmentFlag.AlignCenter); self.image.setMinimumWidth(300); split.addWidget(self.image)
        self.log=QPlainTextEdit(); self.log.setReadOnly(True); self.log.setMaximumBlockCount(2000); self.log.setMaximumHeight(160); layout.addWidget(self.log)
    def browse(self,f):
        p=QFileDialog.getExistingDirectory(self,'Select folder',f.text());
        if p:f.setText(p)
    def scan(self):
        if not self.source.text().strip() or not Path(self.source.text()).is_dir(): QMessageBox.warning(self,'Source','Choose an existing source folder.'); return
        self.run=None; self.buffer=''; self.rows=[]; self.table.setRowCount(0); self.report.setEnabled(False); self.copy.setEnabled(False); self.log.clear(); self.start.setEnabled(False); self.stop.setEnabled(True); self.progress.setRange(0,0)
        args=['-u',str(ROOT/'image_sorter.py'),self.source.text(),'--mode',self.mode.currentText(),'--preset',self.preset.currentText(),'--batch-size',str(self.batch.value()),'--action','preview']
        if self.output.text().strip():args+=['--output',self.output.text()]
        if not self.rec.isChecked():args+=['--flat']
        if getattr(sys, 'frozen', False): args=['--engine']+args[2:]
        self.proc.setProgram(sys.executable); self.proc.setArguments(args); self.proc.start()
    def process_error(self, error):
        self.log.appendPlainText(self.proc.errorString())
        if error == QProcess.ProcessError.FailedToStart:
            self.start.setEnabled(True); self.stop.setEnabled(False)
            self.progress.setRange(0,1); self.progress.setValue(0)
    def read(self):
        s=bytes(self.proc.readAllStandardOutput()).decode('utf-8',errors='replace'); self.log.appendPlainText(s.rstrip()); self.buffer+=s
    def finished(self,code,status):
        self.read(); self.start.setEnabled(True); self.stop.setEnabled(False); self.progress.setRange(0,1); self.progress.setValue(int(code==0))
        if code!=0 or status != QProcess.ExitStatus.NormalExit:return
        for line in self.buffer.splitlines():
            if line.startswith('Done. Output: '):self.run=Path(line[len('Done. Output: '):])
        if not self.run:return
        try:
            with (self.run/'manifest.csv').open(encoding='utf-8-sig',newline='') as f:self.rows=list(csv.DictReader(f))
        except (OSError, csv.Error) as exc:
            QMessageBox.warning(self,'Report unavailable',str(exc)); return
        self.table.setRowCount(len(self.rows))
        for i,r in enumerate(self.rows):
            for j,k in enumerate(['mode','group','source','score','status']):self.table.setItem(i,j,QTableWidgetItem(r[k]))
        self.table.resizeColumnsToContents(); self.report.setEnabled(True); self.copy.setEnabled(True)
        if any(r['status']=='planned' and r['destination'] for r in self.rows): self.apply(prompt_all=True)
    def preview(self):
        i=self.table.currentRow()
        if i<0 or i>=len(self.rows):return
        from image_sorter import load_image
        from PIL.ImageQt import ImageQt
        try:
            r=self.rows[i]; im=load_image(Path(r['destination'] if r['status']=='moved' else r['source'])); im.thumbnail((420,420)); self.image.setPixmap(QPixmap.fromImage(ImageQt(im)))
        except Exception:self.image.setText('Preview unavailable')
    def apply(self, checked=False, prompt_all=False):
        from image_sorter import Row,write_csv,write_report
        from safe_copy import copy_verified, move_verified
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
        self.copy.setEnabled(False);self.start.setEnabled(False)
        self.progress.setRange(0,len(targets));self.progress.setValue(0)
        try:
            with (self.run/'operation_journal.csv').open('a',encoding='utf-8',newline='') as journal:
                writer=csv.writer(journal)
                for n,r in enumerate(targets,1):
                    writer.writerow(['move' if moving else 'copy',r['source'],r['destination'],'started']);journal.flush();os.fsync(journal.fileno())
                    try:
                        (move_verified if moving else copy_verified)(Path(r['source']),Path(r['destination']));r['status']='moved' if moving else 'copied'
                        if moving:
                            for other in self.rows:
                                if other is not r and other['source']==r['source'] and other['status']=='planned':other['status']='source moved to '+r['destination']
                    except Exception as e:r['status']='error: '+str(e)
                    writer.writerow(['move' if moving else 'copy',r['source'],r['destination'],r['status']]);journal.flush();os.fsync(journal.fileno())
                    self.progress.setValue(n)
            rows=[Row(r['mode'],r['group'],Path(r['source']),r['score'],r['note'],Path(r['destination']) if r['destination'] else None,r['status']) for r in self.rows]
            write_csv(self.run,rows);write_report(self.run,rows,'move' if moving else 'copy')
            for i,r in enumerate(self.rows):self.table.item(i,4).setText(r['status'])
            done=sum(r['status']==('moved' if moving else 'copied') for r in targets)
            QMessageBox.information(self,'Finished',f'{done} of {len(targets)} placements completed. See report and operation_journal.csv for details.')
        except Exception as e: QMessageBox.warning(self,'Operation interrupted',str(e)+'\nCheck operation_journal.csv before retrying.')
        finally:self.copy.setEnabled(True);self.start.setEnabled(True)
    def closeEvent(self,e):
        if self.proc.state()!=QProcess.ProcessState.NotRunning:self.proc.kill();self.proc.waitForFinished(3000)
        e.accept()
if __name__=='__main__':
    if len(sys.argv) > 1 and sys.argv[1] == '--engine':
        del sys.argv[1]
        if sys.stdout:
            sys.stdout.reconfigure(line_buffering=True)
        from image_sorter import main
        main()
        sys.exit(0)
    app=QApplication(sys.argv); app.setStyle('Fusion'); w=Window();w.show();sys.exit(app.exec())
