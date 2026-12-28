"""Helpdesk: the sample services (a dental clinic's treatments), for framework/samples.py."""
from app.framework.samples import Samples, Table

SAMPLES = Samples(tables=(Table("helpdesk_offerings", column="offering_id"),))
