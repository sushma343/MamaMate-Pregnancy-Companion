from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("trimester_analysis", "0003_trimesternarrativecache_report_count_at_generation"),
    ]

    operations = [
        migrations.AddField(
            model_name="trimesternarrativecache",
            name="psychometric_count_at_generation",
            field=models.PositiveIntegerField(default=0),
        ),
    ]
