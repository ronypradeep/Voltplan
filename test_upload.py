from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import pymupdf as pdf
import app


class UploadTests(unittest.TestCase):
    def test_upload_and_update(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(app,'database',Path(folder)/'test.sqlite'), patch('vision.shutil.which',return_value=None), patch.dict('os.environ',TESSERACT_CMD=''), patch.dict('sys.modules', pytesseract=None):
            app.init()
            client = app.app.test_client()
            self.assertEqual(client.get('/api/sheets').json, [])
            with pdf.open() as doc:
                page = doc.new_page(width=800,height=600)
                page.insert_text((80,90),'L-01',fontsize=24,color=(.1,.36,.75))
                page.insert_text((80,170),'BEDROOM',fontsize=28)
                png = page.get_pixmap().tobytes('png')
            for n, project in enumerate(['','plan'],1):
                res = client.post('/api/sheets',data={'project':project,'file':(BytesIO(png),'plan.png')})
                self.assertEqual(res.status_code,200,res.data)
                self.assertEqual(res.json['rev'],f'R{n}')
                self.assertEqual(res.json['bom'][2]['quantity'],1)
                self.assertEqual(res.json['bom'][0]['quantity'],0)
                self.assertEqual(client.get('/api/'+str(n)+'/excel').status_code,200)
            self.assertTrue(client.get('/api/1').json['locked'])
