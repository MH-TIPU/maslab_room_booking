from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden
from datetime import datetime, time, date
from .models import Room, Booking, ArchivedBooking
from .forms import BookingForm, CustomLoginForm
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth import logout
from django.http import JsonResponse
from django.views.decorators.http import require_GET

def home(request):
    rooms = Room.objects.all()
    return render(request, "home.html", {"rooms": rooms})

@login_required
def book_room(request, room_id): 
    room = get_object_or_404(Room, pk=room_id)

    # Archive expired bookings
    now = datetime.now()
    active_bookings = Booking.objects.filter(room=room)
    for booking in active_bookings:
        booking_end = datetime.combine(booking.conference_date, booking.end_time)
        if booking_end < now:
            ArchivedBooking.objects.create(
                original_booking_id=booking.id,
                user=booking.user,
                room=booking.room,
                title=booking.title,
                conference_date=booking.conference_date,
                start_time=booking.start_time,
                end_time=booking.end_time,
                additional_support=booking.additional_support,
            )
            booking.delete()

    # Refresh bookings after archival
    bookings = Booking.objects.filter(room=room).order_by('conference_date', 'start_time')
    archived_bookings = ArchivedBooking.objects.filter(room=room).order_by('-archived_at') if request.user.is_staff else None

    if request.method == 'POST':
        form = BookingForm(request.POST)
        if form.is_valid():
            new_booking = form.save(commit=False)
            new_booking.user = request.user
            new_booking.room = room

            today = date.today()
            selected_date = new_booking.conference_date

            if selected_date < today:
                form.add_error('conference_date', "Date cannot be in the past.")
                messages.error(request, "You cannot book a past date.")
            elif new_booking.start_time < time(9, 0) or new_booking.end_time > time(22, 0):
                form.add_error(None, "Booking must be between 9:00 AM and 10:00 PM.")
                messages.error(request, "Booking must be between 9:00 AM and 10:00 PM.")
            elif new_booking.start_time >= new_booking.end_time:
                form.add_error(None, "End time must be after start time.")
                messages.error(request, "End time must be after start time.")
            else:
                conflict = Booking.objects.filter(
                    room=room,
                    conference_date=new_booking.conference_date
                ).exclude(id=new_booking.id).filter(
                    start_time__lt=new_booking.end_time,
                    end_time__gt=new_booking.start_time
                )
                if conflict.exists():
                    form.add_error(None, "This time slot is already booked.")
                    messages.error(request, "This time slot is already booked.")
                else:
                    new_booking.save()
                    messages.success(request, "Booking created successfully.")
                    return redirect('book_room', room_id=room.id)
        else:
            messages.error(request, "Please fillup all the fields.")
    else:
        form = BookingForm()

    return render(request, 'book_room.html', {
        'form': form,
        'room': room,
        'bookings': bookings,
        'archived_bookings': archived_bookings,
    })



@login_required
def delete_booking(request, booking_id):
    booking = get_object_or_404(Booking, pk=booking_id)
    if request.user != booking.user and not request.user.is_superuser:
        return HttpResponseForbidden("You do not have permission to delete this booking.")

    room_id = booking.room.id
    booking.delete()
    messages.success(request, "Booking deleted successfully.")
    return redirect('book_room', room_id=room_id)


@login_required
def edit_booking(request, booking_id):
    booking = get_object_or_404(Booking, pk=booking_id)
    if request.user != booking.user and not request.user.is_superuser:
        return HttpResponseForbidden("You do not have permission to edit this booking.")

    if request.method == 'POST':
        form = BookingForm(request.POST, instance=booking)
        if form.is_valid():
            updated_booking = form.save(commit=False)

            if updated_booking.start_time < time(9, 0) or updated_booking.end_time > time(22, 0):
                form.add_error(None, "Booking must be between 9:00 AM and 10:00 PM.")
                messages.error(request, "Booking must be between 9:00 AM and 10:00 PM.")
            elif updated_booking.start_time >= updated_booking.end_time:
                form.add_error(None, "End time must be after start time.")
                messages.error(request, "End time must be after start time.")
            else:
                conflict = Booking.objects.filter(
                    room=updated_booking.room,
                    conference_date=updated_booking.conference_date
                ).exclude(id=updated_booking.id).filter(
                    start_time__lt=updated_booking.end_time,
                    end_time__gt=updated_booking.start_time
                )
                if conflict.exists():
                    form.add_error(None, "This time slot is already booked.")
                    messages.error(request, "This time slot is already booked.")
                else:
                    updated_booking.save()
                    messages.success(request, "Booking updated successfully.")
                    return redirect('book_room', room_id=updated_booking.room.id)
        else:
            messages.error(request, "Please correct the errors in the form.")
    else:
        form = BookingForm(instance=booking)

    return render(request, 'edit_booking.html', {
        'form': form,
        'booking': booking
    })


def login_view(request):
    if request.user.is_authenticated:
        return redirect('home')

    if request.method == 'POST':
        form = CustomLoginForm(request, data=request.POST)
        if form.is_valid():
            login(request, form.get_user())
            messages.success(request, "Logged in successfully.")
            return redirect('home')
        else:
            messages.error(request, "Invalid username or password.")
    else:
        form = CustomLoginForm()

    return render(request, 'login.html', {'form': form})

def logout_view(request):
    logout(request)
    messages.success(request, "Logged out successfully.")
    return redirect('login')


@login_required
@require_GET
def filter_archived_bookings(request, room_id):
    if not request.user.is_staff:
        return JsonResponse({"error": "Unauthorized"}, status=403)

    from_date = request.GET.get("from")
    to_date = request.GET.get("to")

    try:
        from_date = datetime.strptime(from_date, "%Y-%m-%d").date() if from_date else None
        to_date = datetime.strptime(to_date, "%Y-%m-%d").date() if to_date else None
    except ValueError:
        return JsonResponse({"error": "Invalid date format"}, status=400)

    qs = ArchivedBooking.objects.filter(room_id=room_id)
    if from_date:
        qs = qs.filter(conference_date__gte=from_date)
    if to_date:
        qs = qs.filter(conference_date__lte=to_date)

    data = [
        {
            "title": b.title,
            "user": b.user.get_full_name() or b.user.username,
            "date": b.conference_date.strftime("%Y-%m-%d"),
            "start": b.start_time.strftime("%H:%M"),
            "end": b.end_time.strftime("%H:%M"),
            "notes": b.additional_support or "",
        }
        for b in qs.order_by("-conference_date")
    ]
    return JsonResponse({"bookings": data})

def error_404(request, exception):
    return render(request, "errors/404.html", status=404)

def error_500(request):
    return render(request, "errors/500.html", status=500)

def error_403(request, exception):
    return render(request, "errors/403.html", status=403)