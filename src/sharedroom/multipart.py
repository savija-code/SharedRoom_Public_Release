"""Keep Starlette's bounded multipart spool on the selected data drive too."""

from tempfile import SpooledTemporaryFile

from starlette.formparsers import MultiPartException, MultiPartParser


class LocalMultipartParser(MultiPartParser):
    def __init__(self, headers, stream, *, temp_dir):
        super().__init__(headers, stream, max_files=1, max_fields=0, max_part_size=16384)
        self.temp_dir = temp_dir
        self.header_bytes = 0

    def on_part_begin(self) -> None:
        super().on_part_begin()
        self.header_bytes = 0

    def count_header(self, size: int) -> None:
        self.header_bytes += size
        if self.header_bytes > 16384:
            raise MultiPartException("Multipart headers are too large.")

    def on_header_field(self, data: bytes, start: int, end: int) -> None:
        self.count_header(end - start)
        super().on_header_field(data, start, end)

    def on_header_value(self, data: bytes, start: int, end: int) -> None:
        self.count_header(end - start)
        super().on_header_value(data, start, end)

    def on_headers_finished(self) -> None:
        super().on_headers_finished()
        # The framework has just allocated an empty spool; replace it before any bytes
        # are written. Its normal error cleanup owns the replacement as well.
        part = self._current_part
        if part.file is not None:
            original = part.file.file
            replacement = SpooledTemporaryFile(max_size=self.spool_max_size, dir=self.temp_dir)
            self._files_to_close_on_error.remove(original)
            original.close()
            self._files_to_close_on_error.append(replacement)
            part.file.file = replacement
