"""Package, verify and conditionally promote a staged release."""

from base64 import b64encode
from hashlib import sha256
from http.client import HTTPSConnection, HTTPException
from io import BytesIO
import json
import os
from pathlib import Path
import re
import ssl
from tempfile import NamedTemporaryFile
from zipfile import ZipFile, ZipInfo

from .app_checks import digest
from .infrastructure import invoke, private
from .rules import Invalid, require


def commit(value):
    require(isinstance(value, str) and re.fullmatch("[a-f0-9]{40}", value), "Expected a full Git SHA-1")
    return value


def archive(app, source, revision):
    stream = BytesIO()
    files = source.read(app["deploy"], {}, revision=commit(revision))
    with ZipFile(stream, "w") as out:
        for name in sorted(files):
            info = ZipInfo(name)
            info.external_attr = 0o100644 << 16
            out.writestr(info, files[name].encode())
    return stream.getvalue()


def handoff(app, source, revision):
    """Expose a verified bundle only within the operator's private workspace."""
    from .app_host import trusted
    folder = source.repo.parent / "outbox"
    folder.mkdir(mode=0o700, exist_ok=True)
    trusted(folder)
    target = folder / (commit(revision) + ".zip")
    content = archive(app, source, revision)
    if target.exists():
        require(private(target).read_bytes() == content, "Staging bundle changed")
        return
    with NamedTemporaryFile(dir=folder, delete=False) as stream:
        stream.write(content)
    Path(stream.name).replace(target)


def waiting(app, revision):
    """Poll only the approved read-only staging endpoint until it identifies this revision."""
    from .app_host import remote
    stage = dict(app, url=app["infrastructure"]["provider"]["staging"])
    return remote(stage, revision, wait=True) is None


def aws(p, op, *options):
    args = ["lambda", op, "--function-name", p["function"], "--region", p["function"].split(":")[3],
            "--output", "json", "--cli-connect-timeout", "5", "--cli-read-timeout", "10",
            *options]
    env = dict(AWS_SHARED_CREDENTIALS_FILE=str(private(p["credentials"])), AWS_CONFIG_FILE=os.devnull, AWS_PAGER="",
               AWS_MAX_ATTEMPTS="1", AWS_EC2_METADATA_DISABLED="true", AWS_IGNORE_CONFIGURED_ENDPOINT_URLS="true")
    return invoke(p, args, env)


def alias(p, response):
    require(response["AliasArn"] == p["function"] + ":" + p["alias"]
            and not response.get("RoutingConfig", {}).get("AdditionalVersionWeights")
            and response["RevisionId"] and re.fullmatch("[1-9][0-9]*", response["FunctionVersion"]),
            "Wrong, weighted or unversioned Lambda alias")
    return response["FunctionVersion"], response["RevisionId"]


def versions(app, source, revision=None, version=None):
    p = app["infrastructure"]["provider"]
    fields = "{id:Version,arn:FunctionArn,description:Description,hash:CodeSha256}"
    if version:
        rows = [aws(p, "get-function-configuration", "--qualifier", version, "--query", fields)]
    else:
        rows = aws(p, "list-versions-by-function", "--query", "Versions[]." + fields)
    matches = [v for v in rows if re.fullmatch("[1-9][0-9]*", v["id"])
               and (not version or v["id"] == version)
               and (not revision or v["description"] == "santa:" + revision)]
    require(len(matches) == 1, "Missing or ambiguous Lambda release")
    item = matches[0]
    sha = commit(item["description"].removeprefix("santa:"))
    expected = b64encode(sha256(archive(app, source, sha)).digest()).decode()
    require(item["description"] == "santa:" + sha and item["arn"] == p["function"] + ":" + item["id"]
            and item["hash"] == expected, "Published code differs from the reviewed package")
    return sha, item["id"]


def cluster(p, path, method='GET', payload=None):
    from .static_host import endpoint
    server = endpoint(p["api"])
    ca = private(p["ca"])
    require(sha256(ca.read_bytes()).hexdigest() == p["ca_digest"], "Cluster CA changed")
    headers = {"Authorization": "Bearer " + private(p["credentials"]).read_text().strip(),
               "Content-Type": "application/json-patch+json" if method == "PATCH" else "application/json"}
    conn = HTTPSConnection(server.hostname, server.port, context=ssl.create_default_context(cafile=str(ca)), timeout=8)
    try:
        conn.request(method, path, None if payload is None else json.dumps(payload), headers)
        reply = conn.getresponse()
        require(reply.status == (201 if method == "POST" else 200), "Cluster request failed")
        body = reply.read(2 * 1024 * 1024 + 1)
        require(len(body) <= 2 * 1024 * 1024, "Oversized cluster response")
        value = json.loads(body)
    except (HTTPException, OSError, ValueError):
        raise Invalid("Unconfirmed Kubernetes response") from None
    finally:
        conn.close()
    return value


def service(p, patch=None, details=False):
    path = "/api/v1/namespaces/" + p["namespace"] + "/services/" + p["service"]
    value = cluster(p, path, "GET" if patch is None else "PATCH", patch)
    meta = value["metadata"]
    require(value["kind"] == "Service" and value["apiVersion"] == "v1" and meta["uid"] == p["uid"]
            and meta["name"] == p["service"] and meta["namespace"] == p["namespace"]
            and not meta.get("deletionTimestamp") and meta["resourceVersion"], "Service identity changed")
    info = commit(value["spec"]["selector"]["santa-revision"]), meta["resourceVersion"]
    return (*info, value["spec"]["selector"]) if details else info


def state(app, source):
    p = app["infrastructure"]["provider"]
    if p["kind"] == "kubernetes":
        return service(p)
    version, token = alias(p, aws(p, "get-alias", "--name", p["alias"]))
    return versions(app, source, version=version)[0], token


def staged(app, source, revision):
    from .app_host import remote
    p = app["infrastructure"]["provider"]
    proof = source.repo.parent / "generated" / commit(revision)
    rows = remote(dict(app, url=p["staging"]), revision)
    require(private(proof).read_text().strip() == digest(rows), "Staging differs from reviewed responses")
    if p["kind"] == "lambda":
        versions(app, source, revision=revision)


def switch(app, source, previous, desired, head):
    p = app["infrastructure"]["provider"]
    commit(previous)
    commit(desired)
    version = versions(app, source, revision=desired)[1] if p["kind"] == "lambda" else None
    if version:
        # Refuse the forward switch if the recovery revision is ambiguous.
        versions(app, source, revision=previous)
    active, token = state(app, source)
    require(active == previous and source.git("rev-parse", source.base_ref) == head, "Stale promotion target")
    if p["kind"] == "kubernetes":
        new_token = select(p, token, previous, desired)
    else:
        result = aws(p, "update-alias", "--name", p["alias"], "--function-version", version, "--revision-id", token)
        updated, new_token = alias(p, result)
        require(updated == version and new_token != token, "Unconfirmed Lambda switch")
    require(state(app, source) == (desired, new_token), "Provider changed after switch")
    return dict(revision=desired, cache="absent")


def select(p, token, previous, desired):
    patch = [dict(op="test", path="/metadata/uid", value=p["uid"]),
             dict(op="test", path="/metadata/resourceVersion", value=token),
             dict(op="test", path="/spec/selector/santa-revision", value=previous),
             dict(op="replace", path="/spec/selector/santa-revision", value=desired)]
    updated, new_token = service(p, patch)
    require(updated == desired and new_token != token, "Unconfirmed Service switch")
    return new_token
