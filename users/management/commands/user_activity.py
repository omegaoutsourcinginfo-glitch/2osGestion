"""Show project create/edit activity and ActivityLog history for a user."""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from accounts.models import ActivityLog
from projects.models import Project


class Command(BaseCommand):
    help = (
        "Affiche les projets créés/modifiés et l'historique d'actions "
        "(fichiers, champs) pour un utilisateur (email ou id)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "user",
            nargs="?",
            help="Email ou id utilisateur. Sans valeur: liste tous les utilisateurs.",
        )
        parser.add_argument(
            "--limit",
            type=int,
            default=30,
            help="Nombre max de lignes par section (défaut: 30).",
        )
        parser.add_argument(
            "--all",
            action="store_true",
            help="Affiche les dernières activités de tous les utilisateurs.",
        )

    def handle(self, *args, **options):
        User = get_user_model()
        limit = max(1, options["limit"])
        raw = (options.get("user") or "").strip()

        if options.get("all"):
            self._print_global(limit)
            return

        if not raw:
            self._list_users(User)
            return

        user = self._resolve_user(User, raw)
        self._print_user_header(user)
        self._print_created(user, limit)
        self._print_edited(user, limit)
        self._print_history(user, limit)

    def _list_users(self, User):
        self.stdout.write(self.style.NOTICE("Utilisateurs (passez email ou id):"))
        for u in User.objects.order_by("email"):
            name = u.get_full_name() or "—"
            role = "Admin" if u.kind == User.UserKind.SUPER_ADMIN else "User"
            self.stdout.write(f"  [{u.pk}] {u.email}  |  {name}  |  {role}")

    def _resolve_user(self, User, raw):
        qs = User.objects.all()
        if raw.isdigit():
            user = qs.filter(pk=int(raw)).first()
        else:
            user = qs.filter(email__iexact=raw).first()
            if user is None:
                user = qs.filter(email__icontains=raw).first()
        if user is None:
            raise CommandError(f"Utilisateur introuvable: {raw}")
        return user

    def _print_user_header(self, user):
        name = user.get_full_name() or "—"
        role = "Super Admin" if user.kind == user.UserKind.SUPER_ADMIN else "Utilisateur"
        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS(f"=== {name} <{user.email}> ==="))
        self.stdout.write(f"Rôle: {role}  |  id={user.pk}  |  actif={user.is_active}")
        self.stdout.write("")

    def _print_created(self, user, limit):
        rows = list(
            Project.objects.filter(created_by=user)
            .order_by("-created_at")
            .only("code", "titre", "created_at", "statut_actuel")[:limit]
        )
        self.stdout.write(self.style.NOTICE(f"— Projets créés ({len(rows)})"))
        if not rows:
            self.stdout.write("  (aucun)")
        for p in rows:
            when = p.created_at.strftime("%d/%m/%Y %H:%M") if p.created_at else "—"
            self.stdout.write(f"  + {p.code}  {p.titre}  [{when}]")
        self.stdout.write("")

    def _print_edited(self, user, limit):
        rows = list(
            Project.objects.filter(updated_by=user)
            .order_by("-updated_at")
            .only("code", "titre", "updated_at", "statut_actuel")[:limit]
        )
        self.stdout.write(self.style.NOTICE(f"— Projets modifiés ({len(rows)})"))
        if not rows:
            self.stdout.write("  (aucun)")
        for p in rows:
            when = p.updated_at.strftime("%d/%m/%Y %H:%M") if p.updated_at else "—"
            self.stdout.write(f"  ~ {p.code}  {p.titre}  [{when}]")
        self.stdout.write("")

    def _print_history(self, user, limit):
        entries = list(
            ActivityLog.objects.filter(actor=user).order_by("-created_at")[:limit]
        )
        self.stdout.write(self.style.NOTICE(f"— Historique actions ({len(entries)})"))
        if not entries:
            self.stdout.write("  (aucune — les nouvelles actions apparaîtront ici)")
            self.stdout.write("")
            return
        for entry in entries:
            when = entry.created_at.strftime("%d/%m/%Y %H:%M")
            action = entry.get_action_display().upper()
            code = entry.project_code or "—"
            self.stdout.write(f"  [{when}] {action:16}  {code}  |  {entry.summary}")
            if entry.details:
                self.stdout.write(f"             {entry.details}")
        self.stdout.write("")

    def _print_global(self, limit):
        entries = list(
            ActivityLog.objects.select_related("actor").order_by("-created_at")[:limit]
        )
        self.stdout.write(self.style.SUCCESS(f"=== Dernières activités ({len(entries)}) ==="))
        if not entries:
            self.stdout.write("  (aucune)")
            return
        for entry in entries:
            when = entry.created_at.strftime("%d/%m/%Y %H:%M")
            who = entry.actor.email if entry.actor_id else "—"
            action = entry.get_action_display()
            code = entry.project_code or "—"
            self.stdout.write(f"  [{when}] {who}  ·  {action}  ·  {code}  ·  {entry.summary}")
            if entry.details:
                self.stdout.write(f"             {entry.details}")
