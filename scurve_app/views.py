from django.shortcuts import render

def scurve_page(request):
    return render(request, "scurve_app/scurve.html", {
        "active_app": "scurve",
    })
