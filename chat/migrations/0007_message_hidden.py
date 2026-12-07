from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("chat", "0006_message_report_reason"),
    ]

    operations = [
        migrations.AddField(
            model_name="message",
            name="is_hidden",
            field=models.BooleanField(default=False),
        ),
        migrations.AddConstraint(
            model_name="message",
            constraint=models.CheckConstraint(
                condition=models.Q(is_hidden=False) | models.Q(is_flagged=False),
                name="hidden_message_not_flagged",
            ),
        ),
    ]
