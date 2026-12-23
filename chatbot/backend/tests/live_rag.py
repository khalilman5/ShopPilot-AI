"""Opt-in integration test against both real Ollama models. Run from backend."""
import io
import tempfile
import time
from pathlib import Path

from fastapi.testclient import TestClient
from reportlab.pdfgen.canvas import Canvas

from app.main import create_app


def business(client, name, industry):
    response = client.post("/api/business/profile", json={
        "business_name": name, "industry": industry, "location": "Fès",
        "target_audience": "Familles", "marketing_objective": "Augmenter les ventes",
        "marketing_budget": 800, "currency": "MAD", "preferred_language": "French",
    })
    response.raise_for_status()
    root = "/api/copilot/profiles/" + response.json()["id"]
    conversation = client.post(root + "/conversations", json={}).json()["id"]
    return root + "/documents", root + "/conversations/" + conversation + "/messages"


def ask(client, url, question, language=None):
    response = client.post(url, json={"content": question, "response_language": language})
    assert response.status_code == 201, response.text
    answer = response.json()["assistant"]
    print(question, answer["content"], [(s["name"], s["page"]) for s in answer["sources"]], flush=True)
    return answer


def check(path):
    price = "Quel est le prix du produit AzurX47 ?"
    with TestClient(create_app(path)) as client:
        documents, chat = business(client, "Fil indigo", "Boutique de vêtements")
        other, second = business(client, "Bureau de la place", "Traduction")
        kpi = ask(client, chat, "Quels indicateurs dois-je suivre pour mesurer ma campagne marketing ?")
        assert len(kpi["content"]) > 80 and not kpi["sources"]
        assert any(term in kpi["content"].casefold() for term in
                   ("clic", "conversion", "impression", "acquisition", "portée", "ventes"))
        empty = ask(client, chat, price)
        assert "387" not in empty["content"] and not empty["sources"]
        pdf = io.BytesIO()
        canvas = Canvas(pdf)
        canvas.drawString(48, 720, "Catalogue des produits disponibles")
        canvas.drawString(48, 695, "Veste AzurX47 en coton. Prix : 387 MAD.")
        canvas.save()
        upload = client.post(documents, files={"file": ("Catalogue.pdf", pdf.getvalue(), "application/pdf")})
        assert upload.status_code == 202, upload.text
        doc = upload.json()
        status = documents + "/" + doc["id"]
        deadline = time.monotonic() + 240
        while doc["status"] == "indexing" and time.monotonic() < deadline:
            time.sleep(.4)
            doc = client.get(status).json()
        assert doc["status"] == "ready", doc
        assert client.get(other + "/" + doc["id"]).status_code == 404
        answer = ask(client, chat, price)
        assert "387" in answer["content"] and answer["sources"][0]["document_id"] == doc["id"]
        assert answer["sources"][0]["page"] == 1
        absent = ask(client, second, price, "English")
        assert absent["content"].startswith("Je ne connais pas") and not absent["sources"]
    with TestClient(create_app(path)) as client:
        assert client.get(chat).json()[-1] == answer
        after = ask(client, chat, price)
        assert "387" in after["content"] and after["sources"] == answer["sources"]
        listing = ask(client, chat, "Quels produits sont disponibles dans mon entreprise ?")
        assert "AzurX47" in listing["content"] and listing["sources"]
        assert "un seul produit" not in listing["content"].casefold()
        assert "items mentioned" not in listing["content"].casefold()
        follow_up = ask(client, chat, "Et son prix ?", "English")
        assert "387" in follow_up["content"] and follow_up["sources"][0]["document_id"] == doc["id"]
        assert "the price" not in follow_up["content"].lower()
        transcript = client.get(chat).json()
        assert client.delete(status).status_code == 200
        missing = ask(client, chat, price)
        assert "387" not in missing["content"] and not missing["sources"]
        assert client.get(chat).json()[:-2] == transcript
    print("OK: empty library, private, isolation, restart, deletion, history")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        check(Path(folder) / "live.sqlite3")
