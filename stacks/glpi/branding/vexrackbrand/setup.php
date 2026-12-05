<?php
/**
 * Vexrack Branding - reskins GLPI with Vexrack IT colors and strips GLPI mentions.
 */

function plugin_version_vexrackbrand() {
    return [
        'name'         => 'Vexrack Branding',
        'version'      => '1.0.9',
        'author'       => 'Vexrack IT',
        'license'      => 'proprietary',
        'homepage'     => 'https://vexrack.com',
        'requirements' => [
            'glpi' => [
                'min' => '10.0.0',
                'max' => '12.99.99',
            ],
        ],
    ];
}

function plugin_init_vexrackbrand() {
    global $PLUGIN_HOOKS;
    // Force the Vexrack theme for every session (uniform branding, dark by default).
    if (session_status() === PHP_SESSION_ACTIVE || isset($_SESSION)) {
        $_SESSION['glpipalette'] = 'vexrack';
    }

    $PLUGIN_HOOKS['csrf_compliant']['vexrackbrand'] = true;
    $PLUGIN_HOOKS['add_css']['vexrackbrand']        = 'vexrack.css';
    $PLUGIN_HOOKS['add_javascript']['vexrackbrand'] = 'vexrack.js';
    $PLUGIN_HOOKS['add_css_anonymous_page']['vexrackbrand']        = 'vexrack.css';
    $PLUGIN_HOOKS['add_javascript_anonymous_page']['vexrackbrand'] = 'vexrack.js';

    // GLPI 12 dropped the Documents tab from Tickets (docs live in the timeline).
    // Bring the tab back so signed paperwork is easy to find on the job.
    if (class_exists('CommonGLPI') && class_exists('Document_Item')) {
        CommonGLPI::registerStandardTab('Ticket', 'Document_Item', 40);
        CommonGLPI::registerStandardTab('Problem', 'Document_Item', 40);
        CommonGLPI::registerStandardTab('Change', 'Document_Item', 40);
    }

    // Do not land on Documents by default when opening a ticket from the list.
    // If the last remembered tab was Documents and this request is not an
    // explicit Documents click (no forcetab), force the main Ticket / notes tab.
    if (
        class_exists('Session')
        && !isset($_REQUEST['forcetab'])
        && method_exists('Session', 'getActiveTab')
        && method_exists('Session', 'setActiveTab')
    ) {
        $active = (string) Session::getActiveTab('Ticket');
        if ($active !== '' && str_contains($active, 'Document_Item')) {
            Session::setActiveTab('Ticket', 'Ticket$main');
        }
    }
}

function plugin_vexrackbrand_install() {
    return true;
}

function plugin_vexrackbrand_uninstall() {
    return true;
}
