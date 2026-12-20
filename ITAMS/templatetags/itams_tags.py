from django import template
from ITAMS.reports import format_cell
register=template.Library()
@register.filter
def lookup(obj,field):
 value=obj
 for part in field.split('__'):
  try: value=getattr(value,part)
  except Exception: return ''
 return value

@register.filter
def badge(value):
 """Map a status/type string to a colour class, e.g. 'Under Service' -> b-amber."""
 v=str(value).strip().lower()
 m={'available':'green','active':'green','completed':'green','resolved':'green','returned':'slate','assigned':'blue','in progress':'blue','open':'amber','under service':'amber','under review':'amber','reported':'red','damaged':'red','retired':'slate','inactive':'slate','overdue':'red','expired':'red','expiring in 30 days':'amber','expiring in 90 days':'blue','personal':'violet','infrastructure':'cyan'}
 return 'b-'+m.get(v,'slate')

@register.filter
def cell(value):
 return format_cell(value)
