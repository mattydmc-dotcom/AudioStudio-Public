"""Read-only suggestions and field availability for the manual editor."""
FIELDS = ("title", "artist", "album", "label", "genre", "year")


def effective(field):
    if field not in FIELDS:
        raise ValueError("Campo non valido")
    # Match edit_metadata: an override takes precedence even if empty.
    return (f"CASE WHEN EXISTS(SELECT 1 FROM metadata_overrides WHERE track_id=t.id AND field='{field}') "
            f"THEN json_extract((SELECT value FROM metadata_overrides WHERE track_id=t.id AND field='{field}'),'$') ELSE t.{field} END")


def field_status(catalog, ids):
    if not isinstance(ids, list) or not ids or len(ids) > 10000 or not all(isinstance(i, str) and i for i in ids):
        raise ValueError("Selezione non valida")
    ids = list(dict.fromkeys(ids))
    results = {field: {"missing": 0, "value": None} for field in FIELDS}
    columns = ",".join(effective(f) + " AS " + f for f in FIELDS)
    count = 0
    with catalog.connect() as c:
        for i in range(0, len(ids), 500):
            batch = ids[i:i+500]
            for row in c.execute("SELECT "+columns+" FROM tracks t WHERE id IN ("+",".join("?" for _ in batch)+")", batch):
                count += 1
                for field in FIELDS:
                    value = row[field]
                    results[field]["missing"] += int(value is None or not str(value).strip())
                    if len(ids) == 1:
                        results[field]["value"] = value
    if count != len(ids):
        raise ValueError("Selezione non più disponibile: aggiorna la libreria")
    return results


def suggestions(catalog, field, query=""):
    if field not in FIELDS or not isinstance(query, str) or len(query) > 4096:
        raise ValueError("Ricerca non valida")
    needle = query.strip().casefold()
    with catalog.connect() as c:
        c.create_function("casefold_text", 1, lambda v: str(v or "").casefold(), deterministic=True)
        rows = c.execute(
            "WITH vals AS (SELECT DISTINCT CAST("+effective(field)+" AS TEXT) AS v FROM tracks t) "
            "SELECT v FROM vals WHERE v IS NOT NULL AND trim(v)<>'' "
            "AND instr(casefold_text(v),?)>0 "
            "ORDER BY CASE WHEN instr(casefold_text(v),?)=1 THEN 0 ELSE 1 END,casefold_text(v),v LIMIT 81",
            (needle, needle)).fetchall()
    return {"items": [r[0] for r in rows[:80]], "more": len(rows)>80}
