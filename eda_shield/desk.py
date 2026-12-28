"""Trusted operator's review desk. Only a pre-opened job can lead to native writes."""

from __future__ import annotations

from copy import deepcopy
from secrets import token_hex
from threading import Lock, Thread

from .common import Stop, parse, require, shape
from .domain import Task, protected
from .examples import CASES, example_proposal, sample
from .intent import classify, select
from .model import request_bytes, request_hash
from .project import fresh_output
from .review import Decision, authorized, expected_board, review, supplement
from .workspace import Job


class Desk:
    def __init__(self, workspace=None, out=None, encoder=None):
        self.lock = Lock()
        self.encoder = encoder
        self.job = None
        self.out = None
        self.run = None
        self.intent = None
        self.sequence = token_hex(12)
        self.logs = []
        self.disabled = False
        if workspace:
            self.job = Job.open(workspace)
            self.out = fresh_output(out, self.job.folder, self.job.scan.root) if out else None
            self.case = "native"
            self.task = self.job.task
            self.proposal = None
            self.source = "等待导入"
        else:
            require(not out, "WORKSPACE", "真实输出须搭配工作区使用。")
            self._sample("allow")

    def _sample(self, case):
        require(not self.job and case in CASES, "CASE", "仅演练模式可以切换样例。")
        self.case = case
        self.task, self.proposal, self.revision = sample(case)
        self.source = "预设提案"
        self.run = self.intent = None
        self.logs = []
        self.disabled = False

    def _version(self):
        return self.job.scan.revision if self.job else self.revision

    def _decision(self):
        if self.disabled:
            return Decision("cancelled", "CLOSED", "已结束本次任务，没有生成新的修改。")
        if not self.proposal:
            return Decision("empty", "EMPTY", "请导入已核对过的 JSON 提案。")
        return review(self.task, self.proposal, self._version())

    def state(self):
        d = self._decision()
        task = self.task
        locks = protected(task.board, task.policy)
        parts = task.board["parts"]
        public = task.preview()
        local = []
        for alias, ref in task.refs.items():
            part = parts[ref]
            local.append(
                {
                    "id": alias,
                    "ref": ref,
                    "value": part["value"],
                    "sku": part["sku"],
                    "editable": ref in task.policy["grants"],
                    "nets": list(part["pins"].values()),
                    "locked": any(n in locks for n in part["pins"].values()),
                }
            )
        return {
            "case": self.case,
            "sequence": self.sequence,
            "source": self.source,
            "board": task.board["name"],
            "revision": task.board["revision"][:10],
            "local": local,
            "public": public,
            "fields": task.policy["fields"],
            "locks": locks,
            "required_roles": task.policy.get("required_roles", []),
            "required_values": task.policy.get("required_values", []),
            "chain_ends": task.policy.get("chain_ends", []),
            "reply": self.proposal,
            "decision": d.local(),
            "result": self.run,
            "events": self.logs[-5:],
            "encoder": bool(self.encoder),
            "intent": self.intent,
            "pins": sum(len(p["pins"]) for p in parts.values()),
            "parts": len(parts),
            "can_apply": bool((not self.job or self.out) and not self.run and d.status == "ready"),
            "destination": str(self.out) if self.out else None,
            "workspace": str(self.job.folder) if self.job else None,
            "wire": request_bytes(task).decode(),
            "wire_hash": request_hash(request_bytes(task)),
        }

    def _update(self, label):
        self.sequence = token_hex(12)
        self.logs.append(label)

    def _scope(self, msg):
        require(not self.job, "SCOPE", "真实任务需在本机通过 prepare 重新授权。")
        shape(msg, ("op", "sequence", "fields", "editable", "visible"))
        base, _, _ = sample(self.case)
        config = deepcopy(base.policy)
        for key in ("fields", "editable", "visible"):
            require(
                isinstance(msg[key], list)
                and all(type(k) is str for k in msg[key])
                and len(set(msg[key])) == len(msg[key]),
                "SCOPE",
                "授权列表无效。",
            )
        require(
            set(msg["editable"]) <= set(msg["visible"]) <= set(config["visible"])
            and set(msg["editable"]) <= set(config["grants"]),
            "SCOPE",
            "练习只允许缩小可改范围。",
        )
        config["visible"] = [r for r in config["visible"] if r in msg["visible"]]
        config["grants"] = {r: g for r, g in config["grants"].items() if r in msg["editable"]}
        config["fields"] = msg["fields"]
        task = Task(base.board, config, token_hex(16))
        # A sample reply is always derived from the currently visible aliases.
        refs = list(task.refs)
        if "value" not in config["fields"] or "roles" not in config["fields"]:
            field = next(f for f in ("value", "links", "roles") if f not in config["fields"])
            proposal = {"kind": "ask", "ticket": task.ticket, "field": field}
        elif not {"R3", "R4"} <= set(config["visible"]):
            proposal = None
        else:
            chosen = ["R3", "R5"] if self.case == "mixed" else ["R3", "R4"]
            proposal = example_proposal(task, [a for a in refs if task.refs[a] in chosen])
        self.task, self.proposal = task, proposal
        self.source = "预设提案" if proposal else "等待导入"
        self.intent = None

    def _approve_field(self, field):
        task = supplement(self.task, self.proposal, field, self._version())
        if self.job:
            new = self.job.folder.with_name("shield-" + token_hex(6))
            self.job = Job.open(self.job.extend(self.proposal, field, new))
            self.task = self.job.task
            self.proposal = None
            self.source = "等待新提案"
            self.intent = None
        else:
            self.task = task
            try:
                self.proposal = select(task.preview(), task.policy["task"]["job"])
                self.source = "按角色匹配"
            except Stop:
                self.proposal = None
                self.source = "等待新提案"

    def _native_copy(self, proposal, receipt):
        def progress(label):
            with self.lock:
                self.run = {"status": "busy", "message": label}

        try:
            report = self.job.apply(proposal, receipt, self.out, progress)
            result = {
                "status": "verified",
                "message": "已关闭重开并完成复核",
                "checks": report["checks"],
            }
        except Stop as exc:
            result = {"status": "failed", "message": exc.detail}
        except Exception:
            result = {"status": "failed", "message": "操作未能完成。请检查本机环境并重新准备任务。"}
        with self.lock:
            self.run = result
            self._update(result["message"])

    def _apply(self, msg):
        shape(msg, ("op", "sequence", "receipt", "confirmed"))
        require(msg["confirmed"] is True, "CONSENT", "需要本人核对并确认整批建议。")
        changes = authorized(self.task, self.proposal, msg["receipt"], self._version())
        if self.job:
            require(self.out, "READ_ONLY", "未设置真实输出目录，只支持本机审查。")
            self.run = {"status": "busy", "message": "正在准备副本"}
            Thread(
                target=self._native_copy,
                args=(deepcopy(self.proposal), msg["receipt"]),
                daemon=False,
            ).start()
        else:
            board = expected_board(self.task, changes)
            self.run = {
                "status": "simulated",
                "message": "演练完成，原始样板未变。",
                "changes": [
                    {
                        "ref": c.ref,
                        "value": board["parts"][c.ref]["value"],
                        "sku": board["parts"][c.ref]["sku"],
                    }
                    for c in changes
                ],
            }

    def dispatch(self, msg):
        with self.lock:
            require(isinstance(msg, dict) and type(msg.get("op")) is str, "INPUT", "请求无效。")
            op = msg["op"]
            if op == "state":
                return self.state()
            require(
                msg.get("sequence") == self.sequence, "SEQUENCE", "任务已变化，请刷新本机页面。"
            )
            if op == "sample":
                self._sample(msg.get("case"))
                return self.state_with_update("已切换演练样例")
            require(not self.run and not self.disabled, "CLOSED", "本次操作已结束或正在执行。")
            if op == "scope":
                self._scope(msg)
                label = "已重新生成预览，旧审批作废"
            elif op == "import":
                require(type(msg.get("text")) is str, "INPUT", "请粘贴 JSON。")
                proposal = parse(msg["text"])
                require(
                    isinstance(proposal, dict) and proposal, "SCHEMA", "提案必须为非空 JSON 对象。"
                )
                self.proposal = proposal
                self.source = "手工导入"
                self.intent = None
                label = "已导入并复核提案"
            elif op == "infer":
                require(self.encoder and type(msg.get("text")) is str, "MODEL", "未启用本地模型。")
                scores = self.encoder.scores([msg["text"]])[0]
                chosen = classify(scores)
                self.intent = {"job": chosen, "score": round(max(scores.values()), 3)}
                self.source = "本地语义识别"
                try:
                    self.proposal = select(self.task.preview(), chosen)
                    label = "本机识别需求，按连接匹配器件"
                except Stop as exc:
                    self.proposal = None
                    self.intent["detail"] = label = exc.detail
            elif op == "extend":
                self._approve_field(msg.get("field"))
                label = "已扩展一个字段，请复核新的累计预览"
            elif op == "cancel":
                if self.job:
                    self.job.close("cancelled")
                self.disabled = True
                label = "已结束本次任务"
            elif op == "approve":
                self._apply(msg)
                label = "已确认当前提案"
            else:
                raise Stop("COMMAND", "未知操作。")
            return self.state_with_update(label)

    def state_with_update(self, label):
        self._update(label)
        return self.state()
