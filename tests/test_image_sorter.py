import unittest
from pathlib import Path
import tempfile
import csv
import shutil
import numpy as np
from PIL import Image
from image_sorter import grouped_embeddings, duplicate_rows, sort_images, discover, BKTree

class SorterTests(unittest.TestCase):
    def test_grouping(self):
        items = [(Path('a'),[1.,0.]),(Path('b'),[0.99,0.1]),(Path('c'),[0.,1.])]
        groups, _ = grouped_embeddings(items,0.8)
        self.assertEqual(groups,[[Path('a'),Path('b')],[Path('c')]])

    def test_bktree(self):
        tree=BKTree()
        for i,value in enumerate([0, 1, 7, 255]):
            tree.add(value,i)
        self.assertEqual({i for d,i in tree.query(0,1)}, {0,1})
        self.assertEqual({i for d,i in tree.query(7,2)}, {1,2})

    def test_duplicate_and_copy_and_move(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            src=root/'Images'; src.mkdir()
            (src/'sub').mkdir()
            rng=np.random.default_rng(42)
            image=Image.fromarray(rng.integers(0,256,(128,128,3),dtype=np.uint8))
            image.save(src/'a.png')
            shutil.copy2(src/'a.png',src/'sub'/'a.png')
            image.resize((256,256)).save(src/'resized.png')
            Image.fromarray(rng.integers(0,256,(128,128,3),dtype=np.uint8)).save(src/'other.png')
            output=src/'Output'
            rows=duplicate_rows(discover(src,output,True),8,10)
            by_name={r.source.name:r.group for r in rows}
            self.assertEqual(by_name['a.png'],'Duplicate_0001')
            self.assertEqual(by_name['resized.png'],'Duplicate_0001')
            self.assertEqual(by_name['other.png'],'_Unmatched')
            run=sort_images(src,output,'duplicates','preview','balanced',True,True)
            self.assertTrue((run/'review.html').exists())
            self.assertEqual(len(list(src.rglob('*.png'))),4)
            run=sort_images(src,output,'duplicates','copy','balanced',True,True)
            files=list((run/'Near_Duplicates'/'Duplicate_0001').glob('*.png'))
            self.assertEqual(len(files),3)
            self.assertEqual(len({p.name for p in files}),3)
            self.assertEqual(len(discover(src,output,True)),4)
            run=sort_images(src,output,'duplicates','move','balanced',True,True)
            self.assertTrue((src/'other.png').exists())
            self.assertEqual(len(discover(src,output,True)),1)
            with (run/'manifest.csv').open(encoding='utf-8-sig') as f:
                self.assertEqual(sum(r['status']=='moved' for r in csv.DictReader(f)),3)

if __name__ == '__main__':
    unittest.main()
