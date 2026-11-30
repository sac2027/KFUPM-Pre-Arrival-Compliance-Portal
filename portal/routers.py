"""The roster lives in its own database, as it did on Cloudflare (D1 `pacf-roster` and `pacf-records`)."""

ROSTER_APP = 'roster'
ROSTER_DB = 'roster'


class RosterRouter:
    def db_for_read(self, model, **hints):
        return ROSTER_DB if model._meta.app_label == ROSTER_APP else 'default'

    db_for_write = db_for_read

    def allow_relation(self, obj1, obj2, **hints):
        return (obj1._meta.app_label == ROSTER_APP) == (obj2._meta.app_label == ROSTER_APP)

    def allow_migrate(self, db, app_label, model_name=None, **hints):
        return db == ROSTER_DB if app_label == ROSTER_APP else db == 'default'
