import pytest

from app.config import AppError
from app.crawlers.elsevier import ELSEVIER_STATUS_MAP, extract_uuid, parse_elsevier_response

UUID = "00000000-0000-4000-8000-0000000000ab"


def test_extract_uuid():
    assert extract_uuid(f"https://track.authorhub.elsevier.com/?uuid={UUID.upper()}") == UUID
    assert extract_uuid(UUID) == UUID
    with pytest.raises(AppError):
        extract_uuid("invalid")


@pytest.mark.parametrize(("code", "status"), ELSEVIER_STATUS_MAP.items())
def test_status_codes(code, status):
    assert parse_elsevier_response({"Status": code})["status_title"] == status
    assert parse_elsevier_response({"status": str(code)})["status_title"] == status


def test_fields_and_timeline():
    result = parse_elsevier_response({
        "ManuscriptTitle": "A paper", "JournalName": "A journal", "ReviewSummary": {
            "ReviewInvitationsSent": "more than 10", "ReviewInvitationsAccepted": "2+", "ReviewsCompleted": 0,
        }, "timeline": [{"title": "Submission received", "date": "2026-01-01"}, "Editor assigned", {}],
    })
    assert result["title"] == "A paper" and result["journal_title"] == "A journal"
    assert result["reviewers_invited"] == "more than 10" and result["reviewers_accepted"] == "2+"
    assert result["reports_received"] == "0" and result["events_count"] == 3
    assert result["histories"] == [("Submission received", "2026-01-01"), ("Editor assigned", "")]
    small = parse_elsevier_response({"manuscriptTitle": "Paper", "journalTitle": "Journal", "status": "3",
                                     "reviewSummary": {"reviewInvitationsSent": 0, "reviewsCompleted": "1+"}})
    assert small["title"] == "Paper" and small["status_title"] == "Under Review"
    assert small["reviewers_invited"] == "0" and small["reports_received"] == "1+"
    assert small["reviewers_accepted"] == "" and small["events_count"] is None

    upper_timeline = parse_elsevier_response({"Events": [{"EventText": "Decision made", "EventDate": "2026-12-12"}]})
    assert upper_timeline["histories"] == [("Decision made", "2026-12-12")]
