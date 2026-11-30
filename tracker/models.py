from django.db import models


class TrackerSetting(models.Model):
    key = models.CharField(max_length=100, primary_key=True)
    value = models.TextField(null=True, blank=True)

    class Meta:
        db_table = "settings"

    def __str__(self):
        return f"{self.key}={self.value}"


class WBSNode(models.Model):
    wbs_code = models.CharField(max_length=120, unique=True, db_index=True)
    wbs_level = models.CharField(max_length=20)
    wbs_name = models.CharField(max_length=255)
    phase = models.CharField(max_length=100, null=True, blank=True)
    trade = models.CharField(max_length=100, null=True, blank=True)
    plot = models.CharField(max_length=100, null=True, blank=True)
    block_villa = models.CharField(max_length=50, db_index=True)
    block_name = models.CharField(max_length=150, null=True, blank=True)
    floor = models.CharField(max_length=50, db_index=True)
    floor_order = models.IntegerField(default=0, db_index=True)
    part = models.CharField(max_length=50, null=True, blank=True)
    structural_element = models.CharField(max_length=100, db_index=True)
    bl_start = models.CharField(max_length=20, null=True, blank=True)
    bl_finish = models.CharField(max_length=20, null=True, blank=True)
    duration_d = models.FloatField(default=0)
    total_float = models.FloatField(default=0)
    is_critical = models.BooleanField(default=False)
    ifc_elements_count = models.IntegerField(default=0)

    class Meta:
        db_table = "wbs_nodes"
        ordering = ["floor_order", "bl_start", "wbs_code"]

    def __str__(self):
        return f"{self.wbs_code} ({self.wbs_name})"


class ScheduleActivity(models.Model):
    activity_id = models.CharField(max_length=120, unique=True, db_index=True)
    wbs_code = models.CharField(max_length=120, db_index=True)
    activity_name = models.CharField(max_length=255)
    stage_code = models.CharField(max_length=30, db_index=True)
    stage_label = models.CharField(max_length=100)
    stage_color = models.CharField(max_length=20, default="#3b82f6")
    block_villa = models.CharField(max_length=50, db_index=True)
    floor = models.CharField(max_length=50, db_index=True)
    floor_order = models.IntegerField(default=0, db_index=True)
    part = models.CharField(max_length=50, null=True, blank=True)
    structural_element = models.CharField(max_length=100, db_index=True)
    bl_start = models.CharField(max_length=20, null=True, blank=True)
    bl_finish = models.CharField(max_length=20, null=True, blank=True)
    original_duration = models.FloatField(default=0)
    total_float = models.FloatField(default=0)
    is_critical = models.BooleanField(default=False)
    actual_start = models.CharField(max_length=20, null=True, blank=True)
    actual_finish = models.CharField(max_length=20, null=True, blank=True)
    pct_physical = models.FloatField(default=0.0)
    remaining_d = models.FloatField(null=True, blank=True)
    updated_at = models.CharField(max_length=40, null=True, blank=True)
    updated_by = models.CharField(max_length=80, null=True, blank=True)

    class Meta:
        db_table = "schedule_activities"
        ordering = ["floor_order", "bl_start", "activity_id"]

    def __str__(self):
        return f"{self.activity_id} - {self.activity_name}"


class ElementStage(models.Model):
    model = models.CharField(max_length=50, db_index=True)
    block_villa = models.CharField(max_length=50, db_index=True, null=True, blank=True)
    wbs_code = models.CharField(max_length=120, db_index=True, null=True, blank=True)
    wbs_group = models.CharField(max_length=150, null=True, blank=True)
    wbs_l6 = models.CharField(max_length=150, null=True, blank=True)
    activity_id = models.CharField(max_length=120, db_index=True)
    activity_name = models.CharField(max_length=255, null=True, blank=True)
    stage_code = models.CharField(max_length=30, db_index=True)
    stage_label = models.CharField(max_length=100, null=True, blank=True)
    stage_color = models.CharField(max_length=20, default="#3b82f6")
    bl_start = models.CharField(max_length=20, null=True, blank=True)
    bl_finish = models.CharField(max_length=20, null=True, blank=True)
    duration_d = models.FloatField(default=0)
    total_float = models.FloatField(default=0)
    zone_id = models.CharField(max_length=80, db_index=True, null=True, blank=True)
    zone_group = models.CharField(max_length=80, null=True, blank=True)
    floor_group = models.CharField(max_length=50, db_index=True)
    floor_order = models.IntegerField(default=0, db_index=True)
    part = models.CharField(max_length=50, null=True, blank=True)
    structural_element = models.CharField(max_length=100, db_index=True, null=True, blank=True)
    classification = models.CharField(max_length=80, null=True, blank=True)
    globalid = models.CharField(max_length=64, db_index=True)
    ifc_class = models.CharField(max_length=80, null=True, blank=True)
    type_revit = models.CharField(max_length=200, null=True, blank=True)
    tag = models.CharField(max_length=100, null=True, blank=True)
    mark_ref = models.CharField(max_length=150, null=True, blank=True)
    ifc_storey = models.CharField(max_length=150, null=True, blank=True)
    unit = models.CharField(max_length=30, null=True, blank=True)
    qty = models.FloatField(default=1.0)
    volume_m3 = models.FloatField(default=0.0)
    confidence = models.CharField(max_length=60, default="Source-confirmed")

    class Meta:
        db_table = "elements"


class ElementProgress(models.Model):
    element_id = models.IntegerField(primary_key=True)
    globalid = models.CharField(max_length=64, db_index=True, null=True, blank=True)
    activity_id = models.CharField(max_length=120, db_index=True, null=True, blank=True)
    actual_start = models.CharField(max_length=20, null=True, blank=True)
    actual_finish = models.CharField(max_length=20, null=True, blank=True)
    pct_physical = models.FloatField(null=True, blank=True)
    remaining_d = models.FloatField(null=True, blank=True)
    qty_actual = models.FloatField(null=True, blank=True)
    updated_at = models.CharField(max_length=40, null=True, blank=True)
    updated_by = models.CharField(max_length=80, null=True, blank=True)

    class Meta:
        db_table = "progress"
