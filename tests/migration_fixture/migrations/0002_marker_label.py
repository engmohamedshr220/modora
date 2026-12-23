from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("migration_fixture", "0001_initial")]
    operations = [
        migrations.AddField(
            model_name="marker",
            name="label",
            field=models.CharField(max_length=100, default="upgraded"),
        ),
    ]
