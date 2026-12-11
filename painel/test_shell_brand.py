from base64 import b64decode
from io import BytesIO

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from PIL import Image

from equipe.models import Team, TeamMember
from igrejas.models import Church, ChurchLogo
from .context_processors import shell_logo_data


def logo_png(color):
    output = BytesIO()
    Image.new("RGBA", (192, 192), color).save(output, format="PNG")
    return output.getvalue()


class ShellBrandTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.church = Church.objects.create(name="Igreja logo teste")
        cls.team = Team.objects.create(church=cls.church, name="Equipe")
        users = get_user_model().objects
        cls.user = users.create_user(username="brand_member")
        cls.other = users.create_user(username="brand_other")
        TeamMember.objects.create(team=cls.team, user=cls.user)
        cls.logo = ChurchLogo.objects.create(church=cls.church, image=logo_png("red"))
        cls.url = reverse("painel:availability_list")

    def setUp(self):
        shell_logo_data.cache_clear()
        self.addCleanup(shell_logo_data.cache_clear)
        self.client.force_login(self.user)

    def test_small_inline_logo_is_present_without_image_request(self):
        page = self.client.get(self.url)
        data = page.context["louvor_church_logo_data"]
        self.assertTrue(data.startswith("data:image/png;base64,"))
        self.assertContains(page, data)
        self.assertNotContains(page, reverse("painel:church_logo_image", args=[self.church.pk]))
        with Image.open(BytesIO(b64decode(data.split(",", 1)[1]))) as image:
            self.assertEqual(image.size, (96, 96))

    def test_logo_change_and_removal_refresh(self):
        old = self.client.get(self.url).context["louvor_church_logo_data"]
        self.logo.image = logo_png("blue")
        self.logo.save()
        new = self.client.get(self.url).context["louvor_church_logo_data"]
        self.assertNotEqual(old, new)
        self.logo.delete()
        self.assertNotContains(self.client.get(self.url), "data:image/png;base64,")

    def test_other_user_cannot_receive_cached_logo(self):
        data = self.client.get(self.url).context["louvor_church_logo_data"]
        self.client.force_login(self.other)
        page = self.client.get(self.url)
        self.assertNotContains(page, data)
        self.assertEqual(self.client.get(reverse("painel:church_logo_image", args=[self.church.pk])).status_code, 404)
