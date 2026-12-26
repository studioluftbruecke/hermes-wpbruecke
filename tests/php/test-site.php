<?php
/** The staged brand and the page head. */
require __DIR__ . '/wp-stub.php';

update_option( 'generate_settings', array( 'container_width' => 1200, 'global_colors' => array( array( 'name' => 'Accent', 'slug' => 'accent', 'color' => '#1e73be' ), array( 'name' => 'Base', 'slug' => 'base', 'color' => '#f0f0f0' ) ) ) );
list( $status, $out ) = rest( 'POST', '/wpbruecke/v1/gp/brand', array( 'colors' => array( array( 'slug' => 'Accent', 'name' => 'Accent <b>', 'color' => '#AA3300' ), array( 'slug' => 'brand-2', 'color' => '#112233' ) ) ) );
check( 'a brand is staged for review and changes nothing', 200 === $status && true === $out['staged'] && '#1e73be' === get_option( 'generate_settings' )['global_colors'][0]['color'], $out );
list( $code ) = click( screen(), 'wpbruecke_changeset_apply', array( 'mode' => 'all' ) );
$now          = array_column( get_option( 'generate_settings' )['global_colors'], 'color', 'slug' );
check( 'Apply merges the colours by slug and keeps the rest', 'cs_applied' === $code && array( 'accent' => '#aa3300', 'base' => '#f0f0f0', 'brand-2' => '#112233' ) === $now && 1200 === get_option( 'generate_settings' )['container_width'], $now );

$post      = wp_insert_post( array( 'post_title' => 'T', 'post_status' => 'publish' ) );
Box::$view = $post;
update_post_meta( $post, '_wpbruecke_description', 'A "quoted" <b>line</b>' );
update_post_meta( $post, '_wpbruecke_title', 'SEO title' );
ob_start();
wpbruecke_seo_head();
$head = ob_get_clean();
check( 'the head prints the escaped description', 0 === strpos( $head, '<meta name="description" content="A &quot;quoted&quot; &lt;b&gt;line&lt;/b&gt;" />' ) && false === strpos( $head, '<b>' ), $head );
check( 'and the SEO title', 'SEO title' === wpbruecke_seo_document_title( 'Old' ) && false !== strpos( $head, 'og:title" content="SEO title"' ) );

finish();
