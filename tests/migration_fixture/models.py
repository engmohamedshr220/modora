from django.db import models


class Marker(models.Model):
    value = models.CharField(max_length=100)
    label = models.CharField(max_length=100, default="upgraded")

    def __str__(self):
        return self.value
