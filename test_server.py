from threading import Thread
import unittest
from http.client import HTTPConnection
from local_server import create_server


class LocalServerTests(unittest.TestCase):
    def test_local_upload(self):
        def application(env, start):
            payload = env["wsgi.input"].read(int(env["CONTENT_LENGTH"]))
            start("200 OK", [("Content-Type", "application/octet-stream")])
            return [payload]

        with create_server(application, 0) as server:
            self.assertEqual(server.server_address[0], "127.0.0.1")
            thread = Thread(target=server.serve_forever)
            thread.start()
            client = HTTPConnection(*server.server_address, timeout=5)
            try:
                client.request("POST", "/upload", b"test data")
                response = client.getresponse()
                self.assertEqual(response.status, 200)
                self.assertEqual(response.read(), b"test data")
            finally:
                client.close()
                server.shutdown()
                thread.join()
