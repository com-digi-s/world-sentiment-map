from backend.app.ingest.parser import parse_gkg_row


def test_parse_gkg_row_minimal_valid_record():
    cols = [""] * 17
    cols[1] = "20260101123000"  # V2.1DATE
    cols[8] = "ECON_GROWTH;TAX_FNCACT"
    cols[10] = "1#Berlin#GM#16#52.5200#13.4050#-"
    cols[12] = "John Doe;Jane Doe"
    cols[14] = "Acme Corp"
    cols[16] = "1.5,0,0,0,0,0"
    cols.append("https://example.com/story")

    rec = parse_gkg_row(cols)
    assert rec is not None
    assert rec.tone == 1.5
    assert rec.countries_fips == ["GM"]
    assert "ECON_GROWTH" in rec.themes
    assert rec.url == "https://example.com/story"
