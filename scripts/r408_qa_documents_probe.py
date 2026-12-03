#!/usr/bin/env python3
"""R407 / R408: does QA take a long prompt and read text files the way the web app expects? USD 0: no video is created, nothing is charged, NO model, speech or render call (the converter is a Lambda that only reads files).

  AWS_PROFILE=qa python3 scripts/r408_qa_documents_probe.py --out DIR

Creates a throwaway Cognito user (random email and password, kept in memory), then:
  * capabilities: `prompt_max_chars` 10,000, `paste_to_file_chars`, `documents` (formats, limits);
  * the API edge and the quote take a 9,000 character prompt (the old edge limit was 2,000); Create refuses 10,001 characters BEFORE any charge (400, nothing starts);
  * uploads .txt, .md, .rtf, .docx, a text PDF (A4, Word-like), a slide-like PDF (landscape, few words, PowerPoint-like) and refuses a macro .docx, a fake .docx and a scan-like PDF; polls the status;
  * the quote with the text as `documents` (role, mode, pages, credits line; 6 pages are free, 100 pages add 9).
Then deletes the user. Writes DIR/documents_probe.json (answers with ids and tokens cut) and prints one line per check. Exit code 1 when a check fails.
"""
import argparse
import io
import json
import os
import secrets
import sys
import time
import urllib.error
import urllib.request
import uuid
import zipfile

import boto3

STACK = "videomk-qa"


def docx(paragraphs, extra=None):
    w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="xml" ContentType="application/xml"/></Types>')
        z.writestr("word/document.xml", f'<?xml version="1.0"?><w:document {w}><w:body>{body}</w:body></w:document>')
        for n, d in (extra or []):
            z.writestr(n, d)
    return b.getvalue()


def pdf(pages, landscape, creator):
    from reportlab.lib.pagesizes import A4, landscape as land
    from reportlab.pdfgen import canvas
    b = io.BytesIO()
    size = land((960, 540)) if landscape else A4
    c = canvas.Canvas(b, pagesize=size)
    c.setCreator(creator)
    c._doc.info.producer = creator
    for text in pages:
        y = size[1] - 60
        for line in text.split("\n"):
            c.drawString(50, y, line[:110])
            y -= 16 if not landscape else 40
        c.showPage()
    c.save()
    return b.getvalue()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    sess = boto3.Session(profile_name="qa", region_name="eu-west-1")
    outs = {o["OutputKey"]: o["OutputValue"] for o in sess.client("cloudformation").describe_stacks(StackName=STACK)["Stacks"][0]["Outputs"]}
    base, pool, cid = outs["ApiUrl"].rstrip("/"), outs["UserPoolId"], outs["MobileClientId"]
    idp = sess.client("cognito-idp")
    email, pw = f"r408-{secrets.token_hex(4)}@example.org", "Aa1!" + secrets.token_urlsafe(14)
    idp.admin_create_user(UserPoolId=pool, Username=email, MessageAction="SUPPRESS", UserAttributes=[{"Name": "email", "Value": email}, {"Name": "email_verified", "Value": "true"}])
    idp.admin_set_user_password(UserPoolId=pool, Username=email, Password=pw, Permanent=True)
    sub = idp.admin_get_user(UserPoolId=pool, Username=email)["Username"]
    record = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "checks": [], "status": {}}
    ok = True

    def check(name, cond, detail=""):
        nonlocal ok
        ok = ok and bool(cond)
        record["checks"].append({"check": name, "pass": bool(cond), "detail": str(detail)[:300] if not cond else ""})
        print(("PASS " if cond else "FAIL ") + name + ((" : " + str(detail)[:300]) if not cond else ""), flush=True)

    try:
        token = idp.admin_initiate_auth(UserPoolId=pool, ClientId=cid, AuthFlow="ADMIN_USER_PASSWORD_AUTH", AuthParameters={"USERNAME": email, "PASSWORD": pw})["AuthenticationResult"]["IdToken"]

        def call(method, path, body=None):
            req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None, method=method,
                                         headers={"Content-Type": "application/json", "Authorization": "Bearer " + token, "X-Locale": "en", "X-Platform": "web", "X-App-Version": "r408-probe"})
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    t = r.read().decode()
                    return r.status, (json.loads(t) if t else None)
            except urllib.error.HTTPError as e:
                t = e.read().decode()
                try:
                    return e.code, json.loads(t)
                except ValueError:
                    return e.code, {"raw": t[:200]}

        def upload(fmt, data):
            st, j = call("POST", f"/users/{sub}/decks", {"format": fmt, "size": len(data)})
            if st != 200:
                return st, j, None
            d = j["deck"]
            boundary = uuid.uuid4().hex
            parts = b"".join(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in d["fields"].items())
            parts += f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="x.{fmt}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode() + data + f"\r\n--{boundary}--\r\n".encode()
            req = urllib.request.Request(d["url"], data=parts, method="POST", headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
            urllib.request.urlopen(req, timeout=120).read()
            pst, pj = call("POST", f"/users/{sub}/decks/{d['id']}/process", {})
            if pst not in (200, 202):
                return pst, pj, None
            for _ in range(60):
                time.sleep(3)
                gs, gj = call("GET", f"/users/{sub}/decks/{d['id']}")
                if gs == 200 and gj.get("status") in ("ready", "failed"):
                    return gs, gj, d["id"]
            return 0, {"status": "timeout"}, d["id"]

        st, caps = call("GET", f"/users/{sub}/capabilities")
        check("capabilities answer", st == 200, st)
        check("prompt_max_chars is 10,000 and paste_to_file_chars 5,000", caps.get("prompt_max_chars") == 10000 and caps.get("paste_to_file_chars") == 5000, (caps.get("prompt_max_chars"), caps.get("paste_to_file_chars")))
        d = caps.get("documents") or {}
        check("documents listed (docx txt md rtf pdf, 20 MB, 200 pages)", d.get("formats") == ["docx", "txt", "md", "rtf", "pdf"] and d.get("max_mb") == 20 and d.get("max_pages") == 200, d)

        long_prompt = ("The cat looks at the moon. " * 400)[:9000]
        st, q = call("POST", f"/users/{sub}/videos/quote", {"target_minutes": 1, "resolution": "1080p", "prompt": long_prompt})
        check("the API edge and the quote take a 9,000 character prompt", st == 200 and q.get("credits", 0) > 0, (st, str(q)[:200]))
        st, r = call("POST", f"/users/{sub}/videos/generate", {"prompt": "x" * 10001, "client_request_id": uuid.uuid4().hex})
        check("Create refuses 10,001 characters before any charge", st == 400 and "10000" in json.dumps(r), (st, str(r)[:200]))

        story = " ".join(f"Sentence number {i} of the family trip story, with the sea and the sun." for i in range(1, 1500))   # about 18,000 words: ~40 pages
        results = {}
        for fmt, data in (("txt", story.encode()), ("md", ("# My trip\n\n" + story).encode()), ("rtf", ("{\\rtf1\\ansi " + story + "}").encode()),
                          ("docx", docx([f"Paragraph {i}. " + "We went to the sea in July and he laughed at the waves. " * 8 for i in range(40)]))):
            s, j, did = upload(fmt, data)
            results[fmt] = (s, j, did)
            doc = j.get("doc") or {}
            check(f".{fmt} is read as a reference with pages and words", s == 200 and j.get("status") == "ready" and j.get("kind") == "document" and doc.get("role_suggested") == "reference" and doc.get("words", 0) > 300, (s, str(j)[:300]))
        record["status"] = {k: {"doc": (v[1].get("doc") or {}), "status": v[1].get("status"), "code": v[1].get("code")} for k, v in results.items()}

        script_pages = ["The cat looked at the moon and thought about the long road home through the sleepy village. " * 4 + f"\nPage {i} continues the story with a lot of words about the village and the moon." * 3 for i in range(8)]
        s, j, did_text_pdf = upload("pdf", pdf(script_pages, False, "Microsoft Word"))
        check("a text PDF (A4, Word) is a reference with no pictures", s == 200 and j.get("kind") == "document" and j.get("slides") == 0 and (j.get("doc") or {}).get("role_suggested") == "reference", (s, str(j)[:300]))
        record["status"]["text_pdf"] = j.get("doc")
        slides = [f"Revenue grows\nUp {i} percent this quarter\nNew markets in the north\nNew partners and products" for i in range(12)]
        s, j, did_deck_pdf = upload("pdf", pdf(slides, True, "Microsoft PowerPoint"))
        check("a slide PDF (landscape, few words, PowerPoint) is a deck with 12 slides and keeps its text", s == 200 and j.get("kind") == "deck" and j.get("slides") == 12 and (j.get("doc") or {}).get("role_suggested") == "deck", (s, str(j)[:300]))
        record["status"]["slide_pdf"] = j.get("doc")
        s, j, _ = upload("docx", docx(["hello there friend of mine"], extra=[("word/vbaProject.bin", b"\x00" * 8)]))
        check("a macro .docx is refused with doc_macro", s == 200 and j.get("status") == "failed" and j.get("code") == "doc_macro", (s, str(j)[:200]))
        s, j, _ = upload("docx", b"this is not a zip at all")
        check("a fake .docx is refused (doc_unsupported)", s == 200 and j.get("status") == "failed" and j.get("code") == "doc_unsupported", (s, str(j)[:200]))
        s, j, _ = upload("pdf", pdf([""] * 6, False, "Scanner"))
        check("a PDF with no text and no slide look says doc_no_text", s == 200 and j.get("status") == "failed" and j.get("code") == "doc_no_text", (s, str(j)[:200]))

        txt_id = results["txt"][2]
        st, q0 = call("POST", f"/users/{sub}/videos/quote", {"target_minutes": 1, "resolution": "1080p", "prompt": "Tell it for my kids."})
        st, q1 = call("POST", f"/users/{sub}/videos/quote", {"target_minutes": 1, "resolution": "1080p", "prompt": "Tell it for my kids.", "documents": [{"id": txt_id, "role": "reference", "mode": "auto"}]})
        dq = (q1.get("documents") or [{}])[0]
        pages = dq.get("pages", 0)
        want_extra = max(0, -(-(pages - 10) // 10)) if pages > 10 else 0
        check("the quote resolves the document (reference, notes by default) and prices the pages after 10", st == 200 and dq.get("role") == "reference" and dq.get("mode") == "brief" and dq.get("credits") == want_extra, (st, str(q1.get("documents"))[:300]))
        scale = q1.get("credit_scale") or 1
        lines = [x.get("key") for x in (q1.get("credits_lines") or [])]
        check("the price is the video plus a `documents` line of the pages after 10 (ledger = reference x scale / 10)", q1.get("credits") == q0.get("credits", 0) + -(-want_extra * scale // 10) and ("documents" in lines) == (want_extra > 0),
              (q0.get("credits"), q1.get("credits"), pages, scale, lines))
        st, q2 = call("POST", f"/users/{sub}/videos/quote", {"target_minutes": 1, "resolution": "1080p", "prompt": "Read my script word for word", "documents": [{"id": txt_id, "role": "auto"}]})
        check("words like 'read my script word for word' make it Use as script", st == 200 and (q2.get("documents") or [{}])[0].get("mode") == "verbatim", (st, str(q2.get("documents"))[:200]))
        st, q3 = call("POST", f"/users/{sub}/videos/quote", {"target_minutes": 1, "resolution": "1080p", "documents": [{"id": txt_id, "role": "reference", "mode": "verbatim"}]})
        check("a different mode gives a different price token (the choice is bound)", q3.get("price_token") and q3.get("price_token") != q1.get("price_token"), "")
        st, q4 = call("POST", f"/users/{sub}/videos/quote", {"target_minutes": 1, "resolution": "1080p", "documents": [{"id": "0" * 16}]})
        check("a document that does not exist is refused (nothing priced)", st == 400 and q4.get("code") == "deck_missing", (st, str(q4)[:200]))
    finally:
        try:
            idp.admin_delete_user(UserPoolId=pool, Username=email)
        except Exception as e:   # noqa: BLE001
            print("could not delete the throwaway user:", type(e).__name__, flush=True)
    json.dump(record, open(os.path.join(a.out, "documents_probe.json"), "w"), indent=1)
    print("ALL PASS" if ok else "SOME CHECKS FAILED", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
