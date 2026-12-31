import unittest
import cv2 as cv
import numpy as np
from quality import soft_regions

def sample():
    img=np.full((620,920,3),255,np.uint8)
    for x in [125,370,650]:
        cv.rectangle(img,(x,200),(x+55,315),(30,30,30),2)
    return img

class RegionTests(unittest.TestCase):
    def test_blank_and_sharp(self):
        self.assertEqual(soft_regions(sample()),[])
        self.assertEqual(soft_regions(np.full((180,260,3),255,np.uint8)),[])

    def test_blur_without_symbol(self):
        img=sample()
        img[130:390,80:260]=cv.GaussianBlur(img[130:390,80:260],(0,0),3)
        regions=soft_regions(img)
        self.assertTrue(any(abs(r['x']-150)<60 and abs(r['y']-260)<90 for r in regions))

