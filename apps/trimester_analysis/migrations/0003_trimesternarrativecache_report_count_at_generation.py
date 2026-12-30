from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("trimester_analysis", "0002_trimesternarrativecache_narrative_json"),
    ]

    operations = [
        migrations.AddField(
            model_name="trimesternarrativecache",
            name="report_count_at_generation",
            field=models.PositiveIntegerField(default=0),
        ),
    ]
