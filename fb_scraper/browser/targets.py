"""Chỉ công bố các target do kết nối collector tạo, không nhận tab có sẵn."""


class CollectorTargets:
    def __init__(self, created):
        self.created = created
        self.targets = set()
        self.sessions = set()
        self.pending = {}
        self.buffer = []
        self.rejected = []

    def request(self, message):
        method, params = message.get("method", ""), message.get("params", {})
        target, session = params.get("targetId"), message.get("sessionId")
        blocked = (
            method
            in {"Browser.close", "Target.disposeBrowserContext", "Target.createBrowserContext"}
            or target is not None
            and target not in self.targets
            or session is not None
            and session not in self.sessions
            or method == "Target.detachFromTarget"
            and params.get("sessionId") not in self.sessions
        )
        if blocked:
            response = {
                "id": message["id"],
                "error": {"code": -32000, "message": "Target is outside the collector connection"},
            }
            if session:
                response["sessionId"] = session
            return response
        # Tab ngoài phạm vi không được tạm dừng khi Chrome tự attach cho kết nối này.
        if method == "Target.setAutoAttach" and session is None:
            params["waitForDebuggerOnStart"] = False
        self.pending[message["id"]] = method
        return None

    def response(self, message):
        if "id" not in message:
            return self.event(message)
        method = self.pending.pop(message["id"], None)
        result = message.get("result", {})
        if method == "Target.createTarget" and result.get("targetId"):
            target = result["targetId"]
            self.targets.add(target)
            self.created.add(target)
        if method in {"Target.attachToTarget", "Target.attachToBrowserTarget"} and result.get(
            "sessionId"
        ):
            self.sessions.add(result["sessionId"])
        if method == "Target.getTargets":
            result["targetInfos"] = [
                t for t in result.get("targetInfos", []) if t["targetId"] in self.targets
            ]
        # Chrome gửi attachedToTarget trước response createTarget. Phải phát lại event
        # đó trước response để Playwright biết trang khi new_page() trả về.
        buffered, self.buffer = self.buffer, []
        events = []
        for event in buffered:
            events.extend(self.event(event))
        return events + [message]

    def event(self, message):
        params = message.get("params", {})
        info = params.get("targetInfo", {})
        target = info.get("targetId", params.get("targetId"))
        session = message.get("sessionId")
        method = message.get("method", "")
        # Playwright mở browser-session phụ để new_cdp_session(page). Event này
        # đến trước response attachToBrowserTarget, không phải một tab ngoài phạm vi.
        if (
            method == "Target.attachedToTarget"
            and info.get("type") == "browser"
            and "Target.attachToBrowserTarget" in self.pending.values()
        ):
            self.sessions.add(params["sessionId"])
            return [message]
        if session is not None and session not in self.sessions:
            return []
        owned = target in self.targets or session in self.sessions
        if target is not None and not owned:
            if "Target.createTarget" in self.pending.values() and len(self.buffer) < 256:
                self.buffer.append(message)
            elif method == "Target.attachedToTarget":
                self.rejected.append((params["sessionId"], session))
            return []
        if method == "Target.attachedToTarget":
            self.sessions.add(params["sessionId"])
            if target:
                self.targets.add(target)
        if method == "Target.detachedFromTarget" and params.get("sessionId") not in self.sessions:
            return []
        return [message]
