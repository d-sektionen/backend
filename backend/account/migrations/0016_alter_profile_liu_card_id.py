from django.db import migrations, models
from django.db.models import Count


def remove_duplicate_card_ids(apps, schema_editor):
    """Null out card ids that cannot be made unique.

    We cannot know which profile legitimately owns a card id that is used by
    several profiles, so all of them are cleared and have to be set again.
    """
    Profile = apps.get_model("account", "Profile")

    Profile.objects.filter(liu_card_id="").update(liu_card_id=None)

    duplicate_card_ids = (
        Profile.objects.exclude(liu_card_id__isnull=True)
        .values("liu_card_id")
        .annotate(profile_count=Count("pk"))
        .filter(profile_count__gt=1)
        .values_list("liu_card_id", flat=True)
    )
    Profile.objects.filter(liu_card_id__in=list(duplicate_card_ids)).update(
        liu_card_id=None
    )


class Migration(migrations.Migration):

    dependencies = [
        ("account", "0015_merge_20260209_0915"),
    ]

    operations = [
        migrations.RunPython(remove_duplicate_card_ids, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="profile",
            name="liu_card_id",
            field=models.CharField(
                blank=True, default=None, max_length=17, null=True, unique=True
            ),
        ),
    ]
