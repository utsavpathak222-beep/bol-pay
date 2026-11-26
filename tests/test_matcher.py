

def test_hindi_schwa_and_wale_forms():
    from app.translit import sound_key, to_latin
    assert to_latin("लाजपत") == "laajpat" and to_latin("करना") == "karnaa" and to_latin("नगर") == "nagar"
    assert sound_key("दूधवाले") == sound_key("doodhwala")
    assert sound_key("फल वाले") == sound_key("phal wala")
