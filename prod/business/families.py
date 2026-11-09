"""Count repeated AI capabilities across the agencies of one owner (US federal government,
2024 AI Use Case Inventory, 2,133 use cases, 41 agencies). Families and their keyword
patterns are fixed here before counting; a random sample of each family is printed for a
manual precision check."""
import re, sys, json
import pandas as pd

FAMILIES = {
 "Chatbot or virtual assistant": r"chat ?bot|virtual (agent|assistant)|conversational|chatgpt|copilot|generative ai assistant|llm[- ]based assistant",
 "Document data extraction / OCR": r"\bocr\b|optical character|intelligent document|document (processing|extraction|understanding)|extract(s|ion|ing)? (data|information|fields|key)|form(s)? (processing|digitiz)|digitiz(e|ing|ation)",
 "Speech to text / transcription": r"transcri(be|ption|bing)|speech[- ]to[- ]text|speech recognition",
 "Machine translation": r"\btranslat(e|ion|ing)\b|language translation",
 "Summarization of documents": r"summari[sz](e|ation|ing|es)",
 "Fraud / anomaly detection": r"fraud|anomal(y|ies|ous)|improper payment",
 "Code assistant": r"code (generation|assistant|completion)|coding assistant|github copilot|software development assist",
 "Enterprise search / knowledge retrieval": r"semantic search|enterprise search|knowledge (base|management)|retrieval[- ]augmented|\brag\b|search (tool|engine|capabilit)",
 "Email / correspondence / ticket triage": r"(email|correspondence|ticket|inquir(y|ies)|case)s? (triage|routing|classification|categoriz)|route (emails|inquiries|tickets|correspondence)|triage",
 "Image / object detection": r"object detection|image (classification|recognition|analysis)|computer vision",
 "Forecasting / predictive models": r"forecast",
 "Cybersecurity threat detection": r"cyber|intrusion|malware|phishing",
}

def load(path):
    d = pd.read_csv(path, encoding="latin-1")
    col = lambda p: next(c for c in d.columns if c.startswith(p))
    d = d.rename(columns={col("Use Case Name"): "name", col("Agency Abbreviation"): "agency", col("Bureau"): "bureau",
                          col("What is the intended purpose"): "purpose", col("Describe the AI system"): "outputs",
                          col("Was the AI system involved"): "built", col("Stage of Development"): "stage",
                          col("How are existing data science"): "reuse", col("Provide the Procurement"): "piid"})
    d["text"] = (d["name"].fillna("") + " | " + d["purpose"].fillna("") + " | " + d["outputs"].fillna("")).str.lower()
    return d

if __name__ == "__main__":
    d = load(sys.argv[1])
    out = {"use_cases": len(d), "agencies": int(d["agency"].nunique()), "families": {}}
    for fam, pat in FAMILIES.items():
        m = d[d["text"].str.contains(pat, regex=True)]
        out["families"][fam] = {"use_cases": len(m), "agencies": int(m["agency"].nunique()),
                                "agency_bureau_units": int(m[["agency", "bureau"]].drop_duplicates().shape[0]),
                                "contract_built": int(m["built"].fillna("").str.contains("contract", case=False).sum()),
                                "with_piid": int(m["piid"].notna().sum())}
        if len(sys.argv) > 2:
            print(f"\n### {fam} ({len(m)})")
            for _, r in m.sample(min(10, len(m)), random_state=0).iterrows():
                print(" -", r["agency"], "|", r["name"][:80], "|", str(r["purpose"])[:160].replace("\n", " "))
    print(json.dumps(out, indent=1))
