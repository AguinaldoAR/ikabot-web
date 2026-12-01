"""IP sharing, mapped on s78-br on 2026-12-01 with the owner's test pair.

Read: view=optionsIPSharing&activeTab=tab_optionsIPSharing&ajax=1.
Compose invitation: Diplomacy/friendInviteExistingPlayer, receiverName, msgType=110.
Final form: Messages/send, receiverId, msgType=110, relType/relAction/relCity=0.
Incoming row: sendIKMessage links 112 (accept), 113 (decline).
Active row: sendIKMessage link 114 (cancel), compose form read on 2026-12-01.
All writes require a fresh read; old messages are not proof of an active agreement.
"""
from __future__ import annotations

import html
import re
from urllib.parse import parse_qs, urlsplit

from .base_action import BaseAction
from ..constants import GAME_AJAX_HEADERS
from ..exceptions import ActionError
from ..parsers.json_parser import AjaxResponseParser


def text(value):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", value)).split())


def parse_sharing(payload):
    fragments = [entry[1][1] for entry in payload
                 if isinstance(entry, list) and len(entry) > 1 and entry[0] == "changeView"
                 and isinstance(entry[1], list) and len(entry[1]) > 1
                 and entry[1][0] == "optionsIPSharing" and isinstance(entry[1][1], str)]
    if (not fragments or "friendInviteExistingPlayer" not in fragments[0]
            or not re.search(r'<th\b[^>]*class=["\'][^"\']*\bplayer\b', fragments[0], re.I)):
        raise ActionError("Não foi possível confirmar a lista de partilha no jogo.")
    peers = []
    for row in re.findall(r"<tr\b.*?</tr>", fragments[0], re.S | re.I):
        player = re.search(r'<td\b[^>]*class=["\'][^"\']*\bplayer\b[^"\']*["\'][^>]*>(.*?)</td>', row, re.S | re.I)
        if not player:
            continue
        actions, receiver_id = set(), ""
        for href in re.findall(r'href=["\']([^"\']+)["\']', row, re.I):
            query = parse_qs(urlsplit(html.unescape(href)).query)
            if query.get("view") != ["sendIKMessage"]:
                continue
            candidate = query.get("receiverId", [""])[0]
            if not candidate.isdigit() or (receiver_id and receiver_id != candidate):
                raise ActionError("Parceiro de partilha inconsistente na resposta do jogo.")
            receiver_id = candidate
            actions.update(query.get("msgType", []))
        if not receiver_id or not text(player.group(1)):
            raise ActionError("Parceiro sem identificação na lista de partilha.")
        state = "active" if "114" in actions else "incoming" if "112" in actions else "pending"
        peers.append({"name": text(player.group(1)), "player_id": receiver_id, "state": state})
    return {"peers": peers}


class IPSharingAction(BaseAction):
    def _call(self, data):
        response = self.client._request("POST", self.client._server_url, data={
            "ajax": "1", "actionRequest": self.client._action_request, **data,
        }, headers=GAME_AJAX_HEADERS)
        payload = response.json()
        if not isinstance(payload, list):
            raise ActionError("Resposta inesperada ao consultar partilha de IP.")
        parsed = AjaxResponseParser().parse_response(payload)
        if parsed["new_action_request"]:
            self.client._action_request = parsed["new_action_request"]
        if parsed["errors"] or parsed["reload"]:
            raise ActionError("O jogo recusou a consulta de partilha de IP.")
        return payload

    def read(self):
        return parse_sharing(self._call({"view": "optionsIPSharing", "activeTab": "tab_optionsIPSharing"}))

    def execute(self, mode="read", target_name="", target_player_id=""):
        before = self.read()
        if mode == "read":
            return before
        if mode not in {"invite", "accept", "cancel", "decline"} or not target_name.strip():
            raise ActionError("Operação de partilha inválida.")
        peer = next((p for p in before["peers"] if p["name"].casefold() == target_name.strip().casefold()), None)
        if peer and (mode == "invite" or (mode == "accept" and peer["state"] == "active")):
            return {**before, "already_present": True}
        if peer and target_player_id and peer["player_id"] != str(target_player_id):
            raise ActionError("A identificação do parceiro mudou; atualize os acordos antes de continuar.")
        if mode in {"accept", "decline", "cancel"}:
            if mode == "cancel" and not peer:
                return {**before, "already_absent": True}
            expected_state = "active" if mode == "cancel" else "incoming"
            if not peer or peer["state"] != expected_state:
                raise ActionError("O estado do parceiro mudou no jogo; nenhuma ação foi enviada.")
            code = {"accept": "112", "decline": "113", "cancel": "114"}[mode]
            data = {"view": "sendIKMessage", "receiverId": peer["player_id"], "msgType": code}
        else:
            data = {"action": "Diplomacy", "function": "friendInviteExistingPlayer",
                    "receiverName": target_name.strip(), "msgType": "110"}
        compose = self._call(data)
        body = " ".join(entry[1][1] for entry in compose
                        if isinstance(entry, list) and len(entry) > 1 and entry[0] == "changeView"
                        and isinstance(entry[1], list) and len(entry[1]) > 1
                        and entry[1][0] == "sendIKMessage" and isinstance(entry[1][1], str))
        fields = dict(re.findall(r'name="([^"]+)"[^>]*value="([^"]*)"', body))
        expected = {"invite": "110", "accept": "112", "decline": "113", "cancel": "114"}[mode]
        if (fields.get("action") != "Messages" or fields.get("function") != "send"
                or fields.get("msgType") != expected or not fields.get("receiverId", "").isdigit()
                or (peer and fields["receiverId"] != peer["player_id"])):
            raise ActionError("Formulário de partilha mudou; nenhum pedido foi enviado.")
        # The resolver must actually have displayed the requested player's name.
        if mode == "invite":
            resolved = False
            for tag, inner in re.findall(r"(<a\b[^>]*>)(.*?)</a>", body, re.S | re.I):
                href = re.search(r'href=["\']([^"\']+)["\']', tag, re.I)
                query = parse_qs(urlsplit(html.unescape(href.group(1))).query) if href else {}
                if (query.get("view") == ["avatarProfile"] and query.get("avatarId") == [fields["receiverId"]]
                        and text(inner).casefold() == target_name.strip().casefold()):
                    resolved = True
            if not resolved:
                raise ActionError("Destinatário não confirmado pelo jogo; envio cancelado.")
        self._ajax_request("Messages&function=send", {
            "receiverId": fields["receiverId"], "msgType": expected,
            "relType": "0", "relAction": "0", "relCity": "0", "content": "",
        })
        after = self.read()
        confirmed = next((p for p in after["peers"] if p["player_id"] == fields["receiverId"]), None)
        if mode in {"cancel", "decline"}:
            if confirmed:
                raise ActionError("O jogo ainda mostra o acordo ou pedido. A remoção não foi confirmada; consulte novamente antes de repetir.")
            return {**after, "operation": mode}
        if not confirmed or (mode == "accept" and confirmed["state"] != "active"):
            raise ActionError("Envio realizado, mas o estado não foi confirmado. Atualize a lista antes de tentar novamente.")
        return after
