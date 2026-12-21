"""Gives bills that only have a typed customer name a customer record, so they show on the Customers page.

Customers made this way have no phone number (it was never recorded); add one with Edit on the Customers page.
Bills without a name stay walk-in. Bills that already have a customer are not touched."""
from django.db import migrations


def link(apps, schema_editor):
    Customer = apps.get_model("billing", "Customer")
    Invoice = apps.get_model("billing", "Invoice")
    by_name = {c.name.strip().casefold(): c for c in Customer.objects.all()}
    names = (Invoice.objects.filter(customer__isnull=True).exclude(customer_name="")
             .values_list("customer_name", flat=True).distinct())
    for raw in names:
        key = raw.strip().casefold()
        if not key:
            continue
        customer = by_name.get(key)
        if customer is None:
            customer = by_name[key] = Customer.objects.create(name=raw.strip())
        Invoice.objects.filter(customer__isnull=True, customer_name=raw).update(customer=customer)


class Migration(migrations.Migration):
    dependencies = [("billing", "0003_customer_phone_validator")]
    operations = [migrations.RunPython(link, migrations.RunPython.noop)]
