import os
import tempfile
from collections.abc import Iterator
from pathlib import Path

from app.storage import StorageObjectNotFound

CHUNK_SIZE = 64 * 1024


class LocalStorage:
    """root 아래 디스크에 객체 키를 경로로 그대로 써서 저장한다.

    예: `{root}/{user_id}/{document_id}.pdf`
    """

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        # 키는 서버가 UUID로 만든다. 그래도 root 밖을 가리키는 키는 거부한다.
        if not path.is_relative_to(self.root):
            raise ValueError(f"저장소 밖을 가리키는 키: {key}")
        return path

    def save(self, key: str, data: bytes, content_type: str) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        # 임시 파일에 다 쓴 뒤 바꿔 넣어, 쓰다 실패해도 반쯤 쓴 파일이 남지 않게 한다.
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".upload-")
        try:
            with os.fdopen(fd, "wb") as file:
                file.write(data)
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def open(self, key: str) -> Iterator[bytes]:
        path = self._path(key)
        if not path.is_file():
            raise StorageObjectNotFound(key)
        return self._read_chunks(path)

    @staticmethod
    def _read_chunks(path: Path) -> Iterator[bytes]:
        with path.open("rb") as file:
            while chunk := file.read(CHUNK_SIZE):
                yield chunk

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)
