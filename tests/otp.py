"""Aide aux tests : ouvrir une session staff vérifiée par OTP."""
from django_otp import DEVICE_ID_SESSION_KEY
from django_otp.plugins.otp_totp.models import TOTPDevice


def force_login_verified(client, user):
    """Équivalent de ``client.force_login`` avec un appareil TOTP validé."""
    device, _ = TOTPDevice.objects.get_or_create(user=user, name='test', confirmed=True)
    client.force_login(user)
    session = client.session
    session[DEVICE_ID_SESSION_KEY] = device.persistent_id
    session.save()
    return device
