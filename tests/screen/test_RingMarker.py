import struct

from automaton_commons.screen.markers.RingMarker import RingMarker


def test_RingMarkerTemplateIsA24BitBmpWithItsCenter(tmp_path):
    path = tmp_path / "marker.bmp"
    half = RingMarker.WriteTemplate(str(path), 10, 0xDCDCDC, 0x1E1E1E, 1.4)
    data = path.read_bytes()
    size = (half * 2) + 1
    assert data[:2] == b"BM"
    assert struct.unpack_from("<iiHH", data, 18) == (size, size, 1, 24)
    rowBytes = ((size * 3) + 3) & ~3
    center = 54 + ((size - 1 - half) * rowBytes) + (half * 3)
    assert tuple(data[center:center + 3]) == (0xDC, 0xDC, 0xDC)
    corner = 54 + ((size - 1) * rowBytes)
    assert tuple(data[corner:corner + 3]) == (0xFF, 0x00, 0xFF)
