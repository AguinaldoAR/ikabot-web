"""The real templates, isolated in-memory data, no production or game connection."""
import json
import os
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hub_v2"))
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings.test"
import django
django.setup()
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client, override_settings
from django.utils import timezone
from apps.accounts.models import Account, GameAccount, Node
from apps.diplomacy.models import IPSharingSnapshot
from apps.jobs.models import Job
from apps.orgs.services import default_organization
from apps.settings_app.utils import set_setting

call_command("migrate", verbosity=0)
set_setting("tour_enabled", "0")
org = default_organization()
user = get_user_model().objects.create_user("sharing-browser", is_staff=True, is_superuser=True)
node = Node.objects.create(name="demo", organization=org, transport="https", agent_version="0.3.0", agent_last_seen_at=timezone.now())
characters = []
for index, name in enumerate(["Atlas", "Helios", "Nereu", "Selene", "Orion", "Cronos", "Thalassa"]):
    account = Account.objects.create(node=node, organization=org, label=name, email=f"demo-{index}@example.com")
    ga = GameAccount.objects.create(account=account, name=name, lobby_account_id=1000+index,
        server_id="s78-br",server_number=78,server_language="br")
    IPSharingSnapshot.objects.create(game_account=ga, source_node_id=node.pk, checked_at=timezone.now()-timedelta(minutes=2))
    characters.append(ga)


def save(index, peers, ip=None):
    IPSharingSnapshot.objects.filter(game_account=characters[index]).update(peers=peers, exit_ip=ip)


def peer(index, state):
    return {"name":characters[index].name,"player_id":str(1000+index),"state":state}


save(0, [peer(1,"active")])
save(1, [peer(0,"active")])
IPSharingSnapshot.objects.filter(game_account=characters[0]).update(checked_at=timezone.now()-timedelta(seconds=30))
save(2, [peer(3,"incoming")])
save(3, [peer(2,"pending")])
save(4, [{"name":"Artemis","player_id":"42","state":"pending"}],"192.0.2.20")
save(5, [], "192.0.2.20")
save(6, [{"name":"Poseidon","player_id":"99","state":"active"}])
client=Client()
client.force_login(user)
pages={}
with override_settings(SITE_URL="http://sharing.test", UMAMI_URL="", UMAMI_WEBSITE_ID=""):
    def panel():
        return client.get("/diplomacy/ip-sharing/?panel=1",HTTP_HX_REQUEST="true").content.decode()
    pages["full"]=client.get("/diplomacy/ip-sharing/").content.decode()
    pages["page_partial"]=client.get("/diplomacy/ip-sharing/",HTTP_HX_REQUEST="true",HTTP_HX_BOOSTED="true").content.decode()
    pages["panel"]=panel()
    operation=Job.objects.create(account=characters[0].account,game_account=characters[0],node=node,action_code=32,
        status="running",inputs_json=json.dumps({"mode":"cancel","target_name":"Helios","target_player_id":"1001"}))
    pages["queued"]=panel()
    Job.objects.filter(pk=operation.pk).update(status="error",finished_at=timezone.now())
    pages["failed"]=panel()
    Job.objects.filter(pk=operation.pk).update(status="finished",finished_at=timezone.now())
    IPSharingSnapshot.objects.filter(game_account__in=characters[:2]).update(peers=[], checked_at=timezone.now())
    pages["done"]=panel()
print(json.dumps(pages))
