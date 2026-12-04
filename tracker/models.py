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
    wbs_path = models.TextField(null=True, blank=True)
    xer_seq_order = models.IntegerField(default=999999, db_index=True)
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
    ifc_conc_m3 = models.FloatField(default=0.0)
    xer_conc_m3 = models.FloatField(default=0.0)
    budgeted_cost = models.FloatField(default=0.0)

    class Meta:
        db_table = "wbs_nodes"
        ordering = ["xer_seq_order", "floor_order", "bl_start", "wbs_code"]

    def __str__(self):
        return f"{self.wbs_code} ({self.wbs_name})"


class ScheduleActivity(models.Model):
    activity_id = models.CharField(max_length=120, unique=True, db_index=True)
    wbs_code = models.CharField(max_length=120, db_index=True)
    wbs_path = models.TextField(null=True, blank=True)
    xer_seq_order = models.IntegerField(default=999999, db_index=True)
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
    free_float = models.FloatField(default=0)
    is_critical = models.BooleanField(default=False)
    actual_start = models.CharField(max_length=20, null=True, blank=True)
    actual_finish = models.CharField(max_length=20, null=True, blank=True)
    pct_physical = models.FloatField(default=0.0)
    schedule_pct = models.FloatField(default=0.0)
    remaining_d = models.FloatField(null=True, blank=True)
    planned_qty = models.FloatField(default=0.0)
    actual_qty = models.FloatField(default=0.0)
    remaining_qty = models.FloatField(default=0.0)
    qty_unit = models.CharField(max_length=30, default="m3")
    budgeted_cost = models.FloatField(default=0.0)
    actual_cost = models.FloatField(default=0.0)
    activity_type = models.CharField(max_length=60, default="Task Dependent")
    duration_type = models.CharField(max_length=60, default="Fixed Duration & Units")
    complete_pct_type = models.CharField(max_length=40, default="Physical")
    calendar_name = models.CharField(max_length=120, default="Afrexim - 6 Days 01")
    day_hr_cnt = models.FloatField(default=10.0)
    responsible_manager = models.CharField(max_length=120, default="T-Afrexim Bank")
    primary_resource = models.CharField(max_length=150, null=True, blank=True)
    status_code = models.CharField(max_length=40, default="TK_NotStart")
    cstr_type = models.CharField(max_length=50, default="< None >")
    cstr_date = models.CharField(max_length=20, null=True, blank=True)
    cstr_type2 = models.CharField(max_length=50, default="< None >")
    cstr_date2 = models.CharField(max_length=20, null=True, blank=True)
    expect_end_date = models.CharField(max_length=20, null=True, blank=True)
    suspend_date = models.CharField(max_length=20, null=True, blank=True)
    resume_date = models.CharField(max_length=20, null=True, blank=True)
    budgeted_labor_units = models.FloatField(default=0.0)
    actual_labor_units = models.FloatField(default=0.0)
    remaining_labor_units = models.FloatField(default=0.0)
    at_complete_labor_units = models.FloatField(default=0.0)
    updated_at = models.CharField(max_length=40, null=True, blank=True)
    updated_by = models.CharField(max_length=80, null=True, blank=True)

    class Meta:
        db_table = "schedule_activities"
        ordering = ["floor_order", "bl_start", "activity_id"]

    def __str__(self):
        return f"{self.activity_id} - {self.activity_name}"


class ActivityRelationship(models.Model):
    pred_activity_id = models.CharField(max_length=120, db_index=True)
    pred_activity_name = models.CharField(max_length=255, null=True, blank=True)
    succ_activity_id = models.CharField(max_length=120, db_index=True)
    succ_activity_name = models.CharField(max_length=255, null=True, blank=True)
    rel_type = models.CharField(max_length=10, default="FS")
    lag_days = models.FloatField(default=0.0)
    is_critical = models.BooleanField(default=False)
    is_driving = models.BooleanField(default=True)
    pred_start = models.CharField(max_length=20, null=True, blank=True)
    pred_finish = models.CharField(max_length=20, null=True, blank=True)
    succ_start = models.CharField(max_length=20, null=True, blank=True)
    succ_finish = models.CharField(max_length=20, null=True, blank=True)

    class Meta:
        db_table = "activity_relationships"


class ActivityResource(models.Model):
    activity_id = models.CharField(max_length=120, db_index=True)
    rsrc_short_name = models.CharField(max_length=100, null=True, blank=True)
    rsrc_name = models.CharField(max_length=200, null=True, blank=True)
    rsrc_id_name = models.CharField(max_length=255)
    rsrc_type = models.CharField(max_length=30, default="RT_Labor")
    unit_abbrev = models.CharField(max_length=30, null=True, blank=True)
    price_per_unit = models.CharField(max_length=50, default="0*")
    rate_type = models.CharField(max_length=50, default="Price / Unit")
    rate_source = models.CharField(max_length=50, default="Resource")
    is_primary = models.BooleanField(default=False)
    budgeted_units = models.FloatField(default=0.0)
    actual_units = models.FloatField(default=0.0)
    remaining_units = models.FloatField(default=0.0)
    remaining_per_time = models.CharField(max_length=50, default="0/d")
    role_name = models.CharField(max_length=100, null=True, blank=True)
    cost_account = models.CharField(max_length=100, null=True, blank=True)

    class Meta:
        db_table = "activity_resources"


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
