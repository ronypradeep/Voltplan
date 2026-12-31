import sqlite3
import unittest
import numpy as np
import pymupdf as pdf
from versions import next_version
from circuits import read_blue
from decision import decide


class CoreTests(unittest.TestCase):
    def test_labels(self):
        for font in ('helv','hebo','cour'):
            with self.subTest(font=font), pdf.open() as doc:
                p = doc.new_page(width=1000,height=800)
                for i in range(100):
                    p.insert_text((10+i%10*100,40+i//10*75),f'L-{i:02}',fontsize=24,
                                  fontname=font,color=(.1,.36,.75))
                pix = p.get_pixmap()
                img = np.frombuffer(pix.samples,np.uint8).reshape(800,1000,3)[:,:,::-1]
                hits = read_blue(img)
                self.assertEqual(len(hits),100)
                for name,x,y,score in hits:
                    self.assertEqual(int(name[2:]),x//100+y//75*10)
                self.assertFalse(read_blue(img[:,:,::-1]))

    def test_threshold(self):
        for score in (None,0,79,80,81,99):
            hit = decide(dict(kind='Light',reason='',score=score))
            self.assertEqual(hit['confirmed'], (score or 0)>80)
        self.assertFalse(decide(dict(kind='Switch',reason='Ambiguous symbol',score=98))['confirmed'])

    def test_history(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.execute('CREATE TABLE sheets(id INTEGER PRIMARY KEY,project TEXT,rev TEXT)')
        for project,expected in [('',('Plan','R1',None)),('',('Plan (2)','R1',None)),
                                 ('Plan',('Plan','R2',1)),('Plan',('Plan','R3',3))]:
            version = next_version(db,project,'Plan.png')
            self.assertEqual(version,expected)
            db.execute('INSERT INTO sheets(project,rev) VALUES(?,?)',version[:2])


if __name__ == '__main__':
    unittest.main()
