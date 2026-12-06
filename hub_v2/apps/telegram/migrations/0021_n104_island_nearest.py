"""N-104: the island notice says how close the island is to the player's own cities.

Every saved island text gets the {nearest} line right after its first line (the island), unless it already has it.
"""
from django.db import migrations


def add_nearest(apps, schema_editor):
    Template = apps.get_model("telegram", "NotificationTemplate")
    for tpl in Template.objects.filter(event_key="island_monitor"):
        body = tpl.body_template or ""
        if "{nearest" in body:
            continue
        first, sep, rest = body.partition("\n")
        tpl.body_template = f"{first}\n{{nearest}}{sep}{rest}" if body else "{nearest}"
        tpl.save(update_fields=["body_template"])


def remove_nearest(apps, schema_editor):
    Template = apps.get_model("telegram", "NotificationTemplate")
    for tpl in Template.objects.filter(event_key="island_monitor", body_template__contains="\n{nearest}"):
        tpl.body_template = tpl.body_template.replace("\n{nearest}", "", 1)
        tpl.save(update_fields=["body_template"])


class Migration(migrations.Migration):
    dependencies = [("telegram", "0020_n297_ip_crossing_toggle")]
    operations = [migrations.RunPython(add_nearest, remove_nearest)]
