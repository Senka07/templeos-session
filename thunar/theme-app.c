/* A GTK3 module that changes the theme only of the process that loads it.
 *
 * With GTK_THEME=TempleOS-Thunar Thunar would get the theme, but every program
 * it opens (editor, viewer, browser) would inherit the variable and come out
 * with the theme too. Here the theme comes in as the process's own setting
 * (GtkSettings, which only applies inside it) and the variables that brought
 * the module leave the environment before Thunar opens anything.
 *
 * TEMPLEOS_GTK_ICONS does the same with the icon theme.
 *
 * Usage: GTK_MODULES=/path/theme-app.so TEMPLEOS_GTK_THEME=TempleOS-Thunar \
 *        TEMPLEOS_GTK_ICONS=TempleOS-Thunar thunar
 * Build: gcc -shared -fPIC -o theme-app.so theme-app.c $(pkg-config --cflags --libs gtk+-3.0)
 */
#include <gtk/gtk.h>
#include <string.h>

/* Takes only this module out of GTK_MODULES; the others (canberra etc.) stay. */
static void
remove_from_gtk_modules (void)
{
  const gchar *current = g_getenv ("GTK_MODULES");
  if (current == NULL)
    return;
  gchar **parts = g_strsplit (current, ":", -1);
  GPtrArray *rest = g_ptr_array_new ();
  for (gchar **p = parts; *p != NULL; p++)
    if (**p != '\0' && strstr (*p, "theme-app") == NULL)
      g_ptr_array_add (rest, *p);
  g_ptr_array_add (rest, NULL);
  if (rest->len > 1)
    {
      gchar *joined = g_strjoinv (":", (gchar **) rest->pdata);
      g_setenv ("GTK_MODULES", joined, TRUE);
      g_free (joined);
    }
  else
    g_unsetenv ("GTK_MODULES");
  g_ptr_array_free (rest, TRUE);
  g_strfreev (parts);
}

G_MODULE_EXPORT void
gtk_module_init (gint *argc, gchar ***argv)
{
  const gchar *theme = g_getenv ("TEMPLEOS_GTK_THEME");
  const gchar *icons = g_getenv ("TEMPLEOS_GTK_ICONS");
  GtkSettings *cfg = gtk_settings_get_default ();
  if (theme != NULL && *theme != '\0')
    g_object_set (cfg, "gtk-theme-name", theme, NULL);
  if (icons != NULL && *icons != '\0')
    g_object_set (cfg, "gtk-icon-theme-name", icons, NULL);
  g_unsetenv ("TEMPLEOS_GTK_THEME");
  g_unsetenv ("TEMPLEOS_GTK_ICONS");
  remove_from_gtk_modules ();
}
