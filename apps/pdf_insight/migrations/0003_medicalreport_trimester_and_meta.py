from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("pdf_insight", "0002_alter_medicalreport_options"),
    ]

    operations = [
        migrations.AddField(
            model_name="medicalreport",
            name="trimester",
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="medicalreport",
            name="report_meta",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
