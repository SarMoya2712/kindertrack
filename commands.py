"""Administrative commands; no public registration or default credentials."""
import click
from services.admin_auth import create_admin


def init_app(app):

    @app.cli.command('create-admin')
    @click.option('--email', prompt=True)
    @click.option('--password', prompt=True, hide_input=True, confirmation_prompt=True)
    def create_admin_command(email, password):
        """Create the single administrator (password is prompted without echo)."""
        try:
            create_admin(email, password)
        except ValueError as error:
            raise click.ClickException(str(error)) from None
        click.echo('Administrator created.')
