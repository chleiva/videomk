"""A stand-in for the S3 client the recording render path uses (R314: head_object, download_file, ranged get_object), over local files. No AWS, no network."""
import io
import os
import re
import shutil


class FakeS3:
    def __init__(self, objects):
        self.objects = dict(objects)   # (bucket, key) -> local path
        self.calls = []

    def _path(self, Bucket, Key):
        return self.objects[(Bucket, Key)]

    def head_object(self, Bucket, Key):
        self.calls.append(("head", Bucket, Key))
        p = self._path(Bucket, Key)
        return {"ContentLength": os.path.getsize(p), "ETag": f'"etag-{os.path.getsize(p)}-{int(os.path.getmtime(p))}"'}

    def download_file(self, Bucket, Key, Filename, **kw):
        self.calls.append(("download", Bucket, Key))
        shutil.copyfile(self._path(Bucket, Key), Filename)

    def get_object(self, Bucket, Key, Range=None, **kw):
        self.calls.append(("get", Bucket, Key, Range, kw))
        a, b = (int(x) for x in re.fullmatch(r"bytes=(\d+)-(\d+)", Range).groups())
        with open(self._path(Bucket, Key), "rb") as fh:
            fh.seek(a)
            return {"Body": io.BytesIO(fh.read(b - a + 1))}
