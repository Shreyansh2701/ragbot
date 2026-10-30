<?php
/**
 * GlobalChatbot — WordPress Integration
 * 
 * HOW TO USE:
 * 
 * Option 1: Add to your theme's functions.php
 *   Copy this entire file's contents into your theme's functions.php
 * 
 * Option 2: Use a "Custom HTML" widget or block
 *   Paste only the <script> tag into any page/post using the Custom HTML block.
 * 
 * Option 3: Create a simple plugin
 *   1. Create a file wp-content/plugins/globalchatbot/globalchatbot.php
 *   2. Paste this code
 *   3. Activate in WordPress admin → Plugins
 */

/*
Plugin Name: GlobalChatbot Widget
Description: Adds the GlobalChatbot AI assistant to your WordPress site.
Version: 1.0
*/

function globalchatbot_enqueue_widget() {
    // Replace these with your actual values
    $api_url = 'https://YOUR_DOMAIN';
    $api_key = 'YOUR_API_KEY';
    
    wp_enqueue_script(
        'globalchatbot-widget',
        $api_url . '/widget.js',
        array(),
        '1.0',
        true  // Load in footer
    );
    
    // Pass config to the script
    wp_add_inline_script(
        'globalchatbot-widget',
        'document.querySelector("script[src*=\\"widget.js\\"]").setAttribute("data-api-key", "' . esc_js($api_key) . '");
         document.querySelector("script[src*=\\"widget.js\\"]").setAttribute("data-api-url", "' . esc_url($api_url) . '");',
        'before'
    );
}
add_action('wp_enqueue_scripts', 'globalchatbot_enqueue_widget');
?>
