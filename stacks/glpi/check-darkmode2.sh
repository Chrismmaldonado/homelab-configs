#!/usr/bin/env bash
set -euo pipefail
docker exec glpi sh -c 'grep -rni "dark\|theme\|color_mode\|prefer" /var/www/glpi/templates/layout/parts/user_header.html.twig /var/www/glpi/templates/pages/setup/general/preferences_setup.html.twig 2>/dev/null | head -40'
docker exec glpi sh -c 'ls /var/www/glpi/css_compiled 2>/dev/null; ls /var/www/glpi/public/css_compiled 2>/dev/null | head'
docker exec glpi sh -c 'grep -rni "enable_dark\|is_dark\|darktheme\|Dark mode\|Night mode" /var/www/glpi 2>/dev/null | grep -v node_modules | grep -v ".min." | head -40'
docker exec glpi sh -c 'php -r "include \"/var/www/glpi/inc/based_config.php\"; echo GLPI_VERSION, PHP_EOL;" 2>/dev/null || grep -R "GLPI_VERSION" /var/www/glpi/version* /var/www/glpi/inc/*.php 2>/dev/null | head -5'
