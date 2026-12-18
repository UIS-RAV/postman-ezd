"""Build the API coverage inventory without executing business requests."""
import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import urlopen

METHODS = {"get", "post", "put", "patch", "delete", "head", "options", "trace"}


def read_schema(source):
    if source.startswith("https://"):
        with urlopen(source, timeout=30) as response:
            return json.loads(response.read().decode("utf-8-sig"))
    return json.loads(Path(source).read_text(encoding="utf-8-sig"))


def requests(items, inherited_events=()):
    for item in items:
        events = (*inherited_events, *item.get("event", []))
        if "item" in item:
            yield from requests(item["item"], events)
        if "request" in item:
            yield item["request"], events


def route(url):
    if isinstance(url, dict):
        path = url.get("path")
        if isinstance(path, list):
            return "/" + "/".join(path)
        url = url.get("raw", "")
    return urlsplit(re.sub(r"^\{\{[^}]+\}\}", "", url)).path


def collection_index(directory):
    index = defaultdict(set)
    collection_count = request_count = unresolved = 0
    external = Counter()
    for path in sorted(directory.glob("*.postman_collection.json")):
        collection = read_schema(str(path))
        collection_count += 1
        for request, events in requests(collection["item"], collection.get("event", [])):
            request_count += 1
            url = request.get("url", "") if isinstance(request, dict) else request
            endpoint = route(url)
            endpoint = re.sub(r"^/api\.php(?=/)", "", endpoint)
            if not endpoint or "{{" in endpoint:
                unresolved += 1
                continue
            if not endpoint.startswith("/api/"):
                external[path.name] += 1
                continue
            method = request.get("method", "GET") if isinstance(request, dict) else "GET"
            tests = any(event.get("listen") == "test" and any(event.get("script", {}).get("exec", [])) for event in events)
            index[method.upper(), endpoint].add((path.name, tests))
    if not collection_count:
        raise ValueError(f"No Postman collections in {directory}")
    return index, dict(collections=collection_count, requests=request_count,
                       unresolved=unresolved, other_requests=dict(external))


def operations(schema):
    for path, group in sorted(schema["paths"].items()):
        for method, operation in sorted(group.items()):
            if method not in METHODS:
                continue
            parameters = {}
            for parameter in (*group.get("parameters", []), *operation.get("parameters", [])):
                if "$ref" in parameter:
                    ref = parameter["$ref"]
                    if not ref.startswith("#/"):
                        raise ValueError(f"External parameter reference in {method.upper()} {path}")
                    parameter = schema
                    for segment in ref[2:].split("/"):
                        parameter = parameter[segment.replace("~1", "/").replace("~0", "~")]
                parameters[parameter["in"], parameter["name"]] = parameter
            yield (method.upper(), path), operation, list(parameters.values())


def inventory(schema, collections):
    index, summary = collection_index(collections)
    rows = []
    for key, operation, parameters in operations(schema):
        matches = sorted(index.pop(key, set()))
        rows.append({
            "group": key[1].split("/")[2],
            "method": key[0], "path": key[1],
            "operation_id": operation.get("operationId", ""),
            "summary": operation.get("summary", ""),
            "description": operation.get("description", ""),
            "security": operation.get("security", schema.get("security", [])),
            "parameters": parameters,
            "request_body": operation.get("requestBody", {}),
            "responses": operation.get("responses", {}),
            "postman_collections": sorted({name for name, _ in matches}),
            "postman_test_scripts": sorted({name for name, scripts in matches if scripts}),
            "verified": False,
        })
    summary.update(
        operations=len(rows), groups=dict(Counter(row["group"] for row in rows)),
        with_postman=sum(bool(row["postman_collections"]) for row in rows),
        with_postman_test_script=sum(bool(row["postman_test_scripts"]) for row in rows),
        postman_only=[dict(method=method, path=path, collections=sorted({name for name, _ in index[method, path]}))
                      for method, path in sorted(index)],
    )
    return rows, summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("openapi", help="Local OpenAPI file or HTTPS URL")
    parser.add_argument("--collections", type=Path, default=Path(__file__).resolve().parents[1] / "postman/collections")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not args.collections.is_dir():
        parser.error("collections directory does not exist")
    schema = read_schema(args.openapi)
    rows, summary = inventory(schema, args.collections)
    args.output.mkdir(parents=True, exist_ok=True)
    report = {"openapi": schema["openapi"], "version": schema["info"]["version"],
              "summary": summary, "operations": rows}
    (args.output / "inventory.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    fields = ["group", "method", "path", "summary", "postman_collections", "postman_test_scripts", "verified"]
    with (args.output / "coverage.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, delimiter=";")
        writer.writeheader()
        for row in rows:
            writer.writerow({field: (" | ".join(row[field]) if isinstance(row[field], list) else row[field])
                             for field in fields})
    print(json.dumps({key: value for key, value in summary.items() if key != "postman_only"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
