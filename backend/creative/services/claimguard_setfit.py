"""Local inference only. Run inside the isolated ClaimGuard interpreter."""
import hashlib
import json
import os
from pathlib import Path
import sys

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"

ROOT = Path(os.getenv("CLAIMGUARD_MODEL_DIR") or Path(__file__).resolve().parents[2] / "data/nlp/artifacts/setfit_v2_final")
HEAD_SHA = "1191a8b2e3675a8d2d640e45dfff21184545df7522184d719a3e8b12d9b4db4d"


class SetFitClassifier:
    def __init__(self):
        import joblib
        import sklearn
        import torch
        from sentence_transformers import SentenceTransformer

        torch.set_num_threads(min(4, torch.get_num_threads()))
        self.encoder = SentenceTransformer(str(ROOT), device="cpu", local_files_only=True)
        with (ROOT / "model_head.pkl").open("rb") as head:
            if sklearn.__version__ != "1.7.2" or hashlib.sha256(head.read()).hexdigest() != HEAD_SHA:
                raise ValueError("Unexpected ClaimGuard head or sklearn version")
            head.seek(0)
            self.head = joblib.load(head)
        if list(self.head.classes_) != [0, 1]:
            raise ValueError("Unexpected ClaimGuard labels")

    def predict(self, texts):
        # SetFit config: mean pooling in the saved encoder, no normalization.
        embeddings = self.encoder.encode(texts, normalize_embeddings=False, show_progress_bar=False)
        return self.head.predict(embeddings).tolist()

    def inspect(self, text):
        # Never silently accept a truncated prediction.
        tokens = self.encoder.tokenizer(text, truncation=False, verbose=False)["input_ids"]
        if len(tokens) > self.encoder.max_seq_length:
            return "uncertain"
        return "claim_detected" if self.predict([text])[0] else "no_claim_detected"


if __name__ == "__main__":
    model = SetFitClassifier()
    for line in sys.stdin:
        print(model.inspect(json.loads(line)), flush=True)
