def record_event(*, tenant, actor, action: str, target=None, metadata: dict | None = None, request=None):
    """
    Write one audit log row. Called synchronously from views right after the
    action it describes succeeds (inside the same transaction where
    practical), so the audit trail can never show an event that didn't
    actually happen.
    """
    from apps.audit.models import AuditLog

    ip_address = None
    user_agent = ""
    if request is not None:
        ip_address = _client_ip(request)
        user_agent = request.META.get("HTTP_USER_AGENT", "")[:512]

    return AuditLog.objects.create(
        tenant=tenant,
        actor=actor if getattr(actor, "pk", None) else None,
        action=action,
        target_type=target.__class__.__name__ if target is not None else "",
        target_id=str(getattr(target, "pk", "")) if target is not None else "",
        metadata=metadata or {},
        ip_address=ip_address,
        user_agent=user_agent,
    )


def _client_ip(request):
    forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")
