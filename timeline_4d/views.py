from django.shortcuts import render

def timeline_4d_page(request):
    return render(request, "timeline_4d/timeline.html", {
        "active_app": "timeline_4d",
    })
