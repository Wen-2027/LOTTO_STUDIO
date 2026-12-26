"""Layout quirks of the official yearly files. The data cells are letters, not draws."""
import io
import unittest
import zipfile

from lotto_studio.data import draws
from lotto_studio.data.archive import ArchiveError, read_members

HEADER = "期別,開獎日期,獎號1,獎號2,獎號3,獎號4,獎號5,獎號6,特別號, "
MAPPING = {"period": "期別", "draw_date": "開獎日期", "extra": "特別號",
           **{f"m{i}": f"獎號{i}" for i in range(1, 7)}}


def table(*rows: str, header: str = HEADER) -> bytes:
    return ("\ufeff" + "\n".join([header, *rows]) + "\n").encode("utf-8")


def zipped(name: bytes, utf8: bool = False) -> bytes:
    """A ZIP whose stored member name is exactly ``name``."""
    holder = "x" * len(name)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(holder, b"abc")
    raw = buffer.getvalue().replace(holder.encode(), name)
    if utf8:  # general purpose flag bit 11, local and central headers
        raw = bytearray(raw)
        for at in (raw.index(b"PK\x03\x04") + 7, raw.index(b"PK\x01\x02") + 9):
            raw[at] |= 0x08
    return bytes(raw)


# one cell per named column of HEADER, so that only the shape of a line is tried
CELLS = ",".join("x" * HEADER.rstrip(", ").count(",") + "x")


class CellShapeTest(unittest.TestCase):
    def test_trailing_empty_cells_do_not_shift_columns(self) -> None:
        frame = draws.read_csv(table(CELLS + ",,,,,", CELLS + ",,,,,"))
        self.assertEqual(len(frame), 2)
        for column in MAPPING.values():
            self.assertEqual(frame[column].tolist(), ["x", "x"])

    def test_value_beyond_the_header_is_rejected(self) -> None:
        with self.assertRaisesRegex(draws.DataError, "beyond"):
            draws.read_csv(table(CELLS + ",,,,,x"))

    def test_value_under_a_blank_header_is_rejected(self) -> None:
        with self.assertRaisesRegex(draws.DataError, "blank header"):
            draws.read_csv(table(CELLS + ",x"))

    def test_header_only_and_empty_files(self) -> None:
        self.assertTrue(draws.read_csv(table()).empty)
        with self.assertRaises(draws.DataError):
            draws.read_csv(b"")


class MemberNameTest(unittest.TestCase):
    def test_big5_name_without_utf8_flag(self) -> None:
        name = "測試/大樂透_0000.csv"
        self.assertEqual(list(read_members(zipped(name.encode("cp950")))), [name])

    def test_utf8_flagged_name_is_kept(self) -> None:
        name = "大樂透_0000.csv"
        self.assertEqual(list(read_members(zipped(name.encode("utf-8"), utf8=True))), [name])

    def test_unsafe_name_is_still_refused(self) -> None:
        with self.assertRaises(ArchiveError):
            read_members(zipped("../大".encode("cp950")))


if __name__ == "__main__":
    unittest.main()
