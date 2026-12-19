"""Build the inactive release from the reviewed tree, then test the private staging route."""

from base64 import b64encode
from hashlib import sha256
import re
from tempfile import NamedTemporaryFile
import time

from . import providers
from .app_checks import ENTRIES
from .rules import Invalid, require


def validate(p, external):
    spec = p["pipeline"]
    require(isinstance(spec, dict), "Use an explicit pipeline target")
    staging, production = external(spec["credentials"]), external(p["credentials"])
    require(not staging.samefile(production) and staging.read_bytes().strip() != production.read_bytes().strip(),
            "Use separate staging credentials")
    if p["kind"] == "lambda":
        require(set(spec) == {"alias", "credentials", "dedicated_latest"}
                and spec["dedicated_latest"] is True and spec["alias"] != p["alias"]
                and re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,63}", spec["alias"]),
                "Choose a separate staging alias and a dedicated inactive latest version")
    else:
        require(set(spec) == {"service", "uid", "image", "credentials"}
                and spec["service"] != p["service"] and spec["uid"] != p["uid"]
                and re.fullmatch("[a-z0-9][a-z0-9-]{0,62}", spec["service"])
                and re.fullmatch("[a-zA-Z0-9-]{1,80}", spec["uid"])
                and re.fullmatch(r"[a-z0-9][a-z0-9./:_-]+@sha256:[a-f0-9]{64}", spec["image"]),
                "Pin the staging Service, UID and runtime image digest")


def poll(read, ready, live):
    for attempt in range(24):
        live()
        result = read()
        if ready(result):
            return result
        if attempt != 23:
            time.sleep(2)
    raise Invalid("Stage did not converge. Inspect the inactive release")


def lambda_stage(app, source, p, base, candidate, dry, live):
    def config():
        return providers.aws(p, "get-function-configuration", "--query",
                             "{id:RevisionId,code:CodeSha256,status:LastUpdateStatus,state:State,arn:FunctionArn}")

    current, token = providers.alias(p, providers.aws(p, "get-alias", "--name", p["alias"]))
    require(providers.versions(app, source, version=current)[0] == base, "Staging alias moved")
    latest = config()
    original = b64encode(sha256(providers.archive(app, source, base)).digest()).decode()
    require(latest["arn"] == p["function"] and latest["code"] == original and latest["id"]
            and latest["status"] == "Successful" and latest["state"] == "Active",
            "The dedicated latest version differs from the baseline")
    archive = providers.archive(app, source, candidate)
    expected = b64encode(sha256(archive).digest()).decode()
    with NamedTemporaryFile() as bundle:
        bundle.write(archive)
        bundle.flush()
        live()
        reply = providers.aws(p, "update-function-code", "--revision-id", latest["id"],
                              "--zip-file", "fileb://" + bundle.name,
                              "--query", "{id:RevisionId,code:CodeSha256}", *(["--dry-run"] if dry else []))
    if dry:
        return
    require(reply["code"] == expected and reply["id"] != latest["id"], "Unconfirmed code upload")
    checked = poll(config, lambda r: r["status"] != "InProgress", live)
    require(checked["arn"] == p["function"] and checked["state"] == "Active"
            and checked["status"] == "Successful" and checked["id"] == reply["id"]
            and checked["code"] == expected, "Unexpected Lambda build")
    live()
    published = providers.aws(p, "publish-version", "--revision-id", checked["id"], "--code-sha256", expected,
                              "--description", "santa:" + candidate, "--query", "{id:Version,code:CodeSha256}")
    version = published["id"]
    require(published["code"] == expected and providers.versions(app, source, version=version)[0] == candidate,
            "Unconfirmed published artifact")
    live()
    alias = providers.aws(p, "update-alias", "--name", p["alias"], "--function-version", version,
                          "--revision-id", token)
    updated, new_token = providers.alias(p, alias)
    require(updated == version and new_token != token and
            providers.alias(p, providers.aws(p, "get-alias", "--name", p["alias"])) == (updated, new_token),
            "Unconfirmed staging alias")


def manifests(app, source, p, candidate, selector):
    name = "santa-" + candidate
    labels = dict(selector, **{"santa-revision": candidate})
    files = source.read(app["deploy"], {}, revision=candidate)
    data = {"part" + str(i): text for i, text in enumerate(files.values())}
    items = [dict(key=key, path=path) for key, path in zip(data, files)]
    meta = dict(name=name, namespace=p["namespace"])
    bundle = dict(apiVersion="v1", kind="ConfigMap", metadata=meta, immutable=True, data=data)
    commands = {"python": ["python3", "-B"], "node": ["node"], "php": ["php", "-S", "0.0.0.0:8080"]}
    entry = app["entry"]
    mount = "/srv/santa"
    env = dict(PORT="8080", HOST="0.0.0.0", SANTA_REVISION=candidate)
    container = dict(name="app", image=p["image"], workingDir=mount, command=commands[ENTRIES[entry]] + [entry],
                     env=[dict(name=k, value=v) for k, v in env.items()],
                     securityContext=dict(allowPrivilegeEscalation=False, readOnlyRootFilesystem=True,
                                          capabilities=dict(drop=["ALL"])),
                     resources=dict(limits=dict(cpu="1", memory="384Mi")),
                     readinessProbe=dict(httpGet=dict(path=app["routes"][1], port=8080), periodSeconds=2),
                     volumeMounts=[dict(name="source", mountPath=mount, readOnly=True)])
    template = dict(metadata=dict(labels=labels),
                    spec=dict(automountServiceAccountToken=False, enableServiceLinks=False,
                              securityContext=dict(runAsNonRoot=True, runAsUser=65534,
                                                   seccompProfile=dict(type="RuntimeDefault")),
                              containers=[container], volumes=[dict(name="source", configMap=dict(name=name, items=items))]))
    deployment = dict(apiVersion="apps/v1", kind="Deployment", metadata=meta,
                      spec=dict(replicas=1, selector=dict(matchLabels=labels), template=template))
    return bundle, deployment


def check_deployment(item, requested):
    """Allow API defaults, but reject mutations to the requested pod or additional workloads."""
    def matches(actual, expected):
        if isinstance(expected, dict):
            return isinstance(actual, dict) and all(k in actual and matches(actual[k], v) for k, v in expected.items())
        if isinstance(expected, list):
            return (isinstance(actual, list) and len(actual) == len(expected)
                    and all(matches(a, b) for a, b in zip(actual, expected)))
        return type(actual) is type(expected) and actual == expected

    require(matches(item, requested) and not item["metadata"].get("deletionTimestamp"),
            "Staging deployment differs from the requested build")
    pod = item["spec"]["template"]["spec"]
    container = pod["containers"][0]
    require(not any(pod.get(k) for k in ("initContainers", "hostNetwork", "hostPID", "hostIPC"))
            and not container.get("args") and not container.get("envFrom")
            and not container["securityContext"].get("privileged"), "Unexpected staging privileges")


def kube_stage(app, source, p, base, candidate, dry, live):
    _, token, selector = providers.service(p, details=True)
    require(selector == providers.service(app["infrastructure"]["provider"], details=True)[2]
            and selector["santa-revision"] == base and len(selector) > 1, "Staging and live selectors differ")
    bundle, deployment = manifests(app, source, p, candidate, selector)
    namespace = p["namespace"]
    path = "/apis/apps/v1/namespaces/" + namespace + "/deployments"
    suffix = "?dryRun=All" if dry else ""
    live()
    config = providers.cluster(p, "/api/v1/namespaces/" + namespace + "/configmaps" + suffix, "POST", bundle)
    require(config.get("immutable") is True and config["data"] == bundle["data"] and not config.get("binaryData")
            and config["metadata"]["namespace"] == namespace
            and config["metadata"]["name"] == bundle["metadata"]["name"], "Unconfirmed immutable source")
    live()
    built = providers.cluster(p, path + suffix, "POST", deployment)
    name = deployment["metadata"]["name"]
    check_deployment(built, deployment)
    if dry:
        return
    uid = built["metadata"]["uid"]

    def ready(item):
        check_deployment(item, deployment)
        require(item["metadata"]["uid"] == uid and item["metadata"]["generation"] == built["metadata"]["generation"],
                "Deployment changed during staging")
        status = item.get("status", {})
        return (status.get("observedGeneration") == item["metadata"]["generation"]
                and status.get("availableReplicas") == status.get("updatedReplicas") == 1)

    poll(lambda: providers.cluster(p, path + "/" + name), ready, live)
    live()
    updated = providers.select(p, token, base, candidate)
    require(providers.service(p) == (candidate, updated), "Staging Service changed")


def prepare(app, source, base, candidate, dry=False):
    """Run inside the delivery reservation, or validate provider requests during setup."""
    from .app_host import remote, verified_rows
    from .app_checks import digest
    from .infrastructure import private
    provider = app["infrastructure"]["provider"]
    p = provider | provider["pipeline"]
    providers.commit(candidate)
    require(provider["staging"] not in provider["origins"], "Separate staging from live traffic")
    target = dict(app, url=provider["staging"])

    def live():
        if not dry:
            require(not (source.repo.parent / "suspended").exists(), "Staging suspended")
        require(source.git("rev-parse", source.base_ref) == base and providers.state(app, source)[0] == base,
                "Live revision changed while preparing staging")

    live()
    if dry:
        require(remote(target, base) == verified_rows(app, source, base), "Unhealthy staging baseline")
    else:
        require(source.git("rev-list", "--parents", "-1", candidate).split() == [candidate, base],
                "Unexpected staging parent")
    if p["kind"] == "lambda":
        lambda_stage(app, source, p, base, candidate, dry, live)
    else:
        kube_stage(app, source, p, base, candidate, dry, live)
    if not dry:
        rows = poll(lambda: remote(target, candidate, wait=True), lambda result: result is not None, live)
        proof = private(source.repo.parent / "generated" / candidate)
        require(digest(rows) == proof.read_text().strip(), "Staging differs from the independent review")
        providers.staged(app, source, candidate)
        live()
