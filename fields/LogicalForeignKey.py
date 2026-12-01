from django.db import models


class LogicalForeignKeyExplain(models.ForeignKey):
    """ForeignKey to a model in another DB: stores only the id, no DB constraint, reads from management."""

    def __init__(self, *args, database=None, **kwargs):
        # No cascade: Django can't delete across databases.
        kwargs['on_delete'] = models.DO_NOTHING
        # Database the referenced model lives in.
        self.cross_database = "management"
        # No SQL FOREIGN KEY: the target table is in another database.
        kwargs["db_constraint"] = False
        super().__init__(*args, **kwargs)

    def db_type(self, connection):
        # Column is a plain integer holding the related id.
        return "integer"

    def deconstruct(self):
        # Used by makemigrations to write the field back with its extra kwargs.
        name, path, args, kwargs = super().deconstruct()
        kwargs["database"] = self.cross_database
        kwargs["db_constraint"] = False
        return name, path, args, kwargs

    def get_object(self, instance):
        # Fetch the related row (e.g. User by instance.user_id) from the management DB.
        target_model = self.remote_field.model
        value = getattr(instance, self.attname)
        if not value:
            return None
        return target_model.objects.using("management").filter(pk=value).first()

    def contribute_to_class(self, cls, name, **kwargs):
        # Normal ForeignKey setup; installs Django's instance.user descriptor (routed to management by TenantRouter).
        super().contribute_to_class(cls, name, **kwargs)

        # Read-only accessor that loads the object via get_object and caches it on the instance.
        def get_related(instance):
            cached = instance._state.fields_cache.get(self.name)
            if cached:
                return cached
            obj = self.get_object(instance)
            instance._state.fields_cache[self.name] = obj
            return obj

        # self.name has no "_id" (user -> "u"), so this accessor is not instance.user.
        accessor_name = self.name[:-3]
        # Skip if a real field has that name: a setter-less property would shadow it.
        if accessor_name and not _has_field(cls, accessor_name):
            setattr(cls, accessor_name, property(get_related))


def _has_field(model, name):
    """Whether ``model`` already declares a field called ``name``."""
    try:
        model._meta.get_field(name)
    except Exception:
        return False
    return True
