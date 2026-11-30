from types import SimpleNamespace

from app.services.rag import _redact_identity, _search_terms


def test_summary_redacts_patient_name_and_external_identifier():
    patient = SimpleNamespace(display_name="Fictional Devika Rao", external_ref="DEMO-481")

    result = _redact_identity(
        "Fictional Devika Rao reported symptoms; reference DEMO-481.", patient
    )

    assert "Devika" not in result
    assert "DEMO-481" not in result
    assert result.count("patient") == 2


def test_search_terms_normalize_and_deduplicate():
    assert _search_terms("Ringing, RINGING in left-ear!") == [
        "ringing",
        "in",
        "left-ear",
    ]
