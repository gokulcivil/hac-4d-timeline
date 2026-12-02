from django.contrib import admin
from .models import (
    TrackerSetting,
    WBSNode,
    ScheduleActivity,
    ActivityRelationship,
    ActivityResource,
    ElementStage,
    ElementProgress,
)

admin.site.register(TrackerSetting)
admin.site.register(WBSNode)
admin.site.register(ScheduleActivity)
admin.site.register(ActivityRelationship)
admin.site.register(ActivityResource)
admin.site.register(ElementStage)
admin.site.register(ElementProgress)
