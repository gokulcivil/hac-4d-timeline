from django.shortcuts import render

def viewer_page(request):
    return render(request, "viewer_app/viewer.html", {
        "active_app": "viewer",
        "embed_mode": request.GET.get("embed") == "1",
        "query_string": request.META.get("QUERY_STRING", ""),
    })
