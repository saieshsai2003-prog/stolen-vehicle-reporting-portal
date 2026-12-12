from django import template
from vehicles.models import mask_vehicle_number

register = template.Library()


@register.filter(name="mask_number")
def mask_number(value):
    return mask_vehicle_number(value)
