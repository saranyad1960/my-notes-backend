import django.core.validators
from django.db import migrations, models


def add_country_code(apps, schema_editor):
    """Numbers saved before country codes were required are all 10-digit Indian ones."""
    User = apps.get_model('accounts', 'User')
    users = list(User.objects.filter(phone__regex=r'^[0-9]{10}$').only('id', 'phone'))
    for user in users:
        user.phone = f'+91{user.phone}'
    User.objects.bulk_update(users, ['phone'], batch_size=500)


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0002_user_is_verified'),
    ]

    operations = [
        migrations.AlterField(
            model_name='user',
            name='phone',
            field=models.CharField(max_length=16, null=True, unique=True, validators=[django.core.validators.RegexValidator('^\\+[1-9][0-9]{1,14}\\Z', 'Enter the phone number with its country code, such as +919876543210.')]),
        ),
        migrations.RunPython(add_country_code),
    ]
