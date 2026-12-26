<?php
/**
 * SEO title, description fields, and basic Open Graph tags (M-C3, A66, R32).
 *
 * _wpbruecke_description and _wpbruecke_title are post meta a drafter can set over REST. They and
 * basic Open Graph tags (og:title, og:description, og:url, og:type, og:image, og:locale) are printed
 * into the page head only when no SEO plugin is active (JSON-LD is intentionally omitted per D70).
 * With Yoast SEO, Rank Math or SEOPress active, their description keys are registered
 * for REST instead, and our head tags are suppressed.
 *
 * @package WPBrueckeConnector
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

/**
 * Post types that get the fields.
 *
 * @return string[]
 */
function wpbruecke_seo_post_types() {
	return array( 'post', 'page' );
}

/**
 * Meta auth: the current user can edit that post.
 *
 * @param bool   $allowed  Unused.
 * @param string $meta_key Unused.
 * @param int    $post_id  Post ID.
 * @return bool
 */
function wpbruecke_meta_auth( $allowed, $meta_key, $post_id ) {
	return current_user_can( 'edit_post', (int) $post_id );
}

/**
 * Meta auth of the link from a staged copy to its live post: set once, by whoever makes the copy. The person who
 * applies the copy has seen which post it changes, so nobody may point it at another one later.
 *
 * @param bool   $allowed  Unused.
 * @param string $meta_key Meta key.
 * @param int    $post_id  Post ID.
 * @return bool
 */
function wpbruecke_source_auth( $allowed, $meta_key, $post_id ) {
	$stored = wpbruecke_stored_meta( (int) $post_id );
	return empty( $stored[ $meta_key ][0] ) && wpbruecke_meta_auth( $allowed, $meta_key, $post_id );
}

/**
 * The meta rows of a post as they are stored, read from the database. get_post_meta() goes through filters, and
 * plugins answer differently there in wp-admin, over REST and on the site; some also write that answer into the
 * object cache, where update_meta_cache() finds it.
 *
 * @param int $post_id Post ID.
 * @return array<string,string[]> Raw values, arrays serialized.
 */
function wpbruecke_stored_meta( $post_id ) {
	global $wpdb;
	$meta = array();
	// phpcs:ignore WordPress.DB.DirectDatabaseQuery -- the cache is what must not answer here.
	$rows = $wpdb->get_results( $wpdb->prepare( "SELECT meta_key, meta_value FROM {$wpdb->postmeta} WHERE post_id = %d ORDER BY meta_id ASC", (int) $post_id ) );
	foreach ( (array) $rows as $row ) {
		$meta[ $row->meta_key ][] = (string) $row->meta_value;
	}
	return $meta;
}

/**
 * The description meta key of each supported SEO plugin.
 *
 * @return array<string,string>
 */
function wpbruecke_seo_plugin_keys() {
	return array(
		'yoast'    => '_yoast_wpseo_metadesc',
		'rankmath' => 'rank_math_description',
		'seopress' => '_seopress_titles_desc',
	);
}

/**
 * Whether any external SEO plugin owns head tags (including AIOSEO and The SEO Framework).
 *
 * @return bool
 */
function wpbruecke_seo_has_external_plugin() {
	if ( wpbruecke_seo_plugin() ) {
		return true;
	}
	if ( defined( 'AIOSEO_VERSION' ) || defined( 'THE_SEO_FRAMEWORK_VERSION' ) ) {
		return true;
	}
	return false;
}

/**
 * Register the meta fields.
 */
function wpbruecke_register_meta() {
	$revisions = version_compare( get_bloginfo( 'version' ), '6.4', '>=' );
	$text      = array(
		'type'              => 'string',
		'single'            => true,
		'default'           => '',
		'show_in_rest'      => true,
		'sanitize_callback' => 'sanitize_text_field',
		'auth_callback'     => 'wpbruecke_meta_auth',
	);
	if ( $revisions ) {
		$text['revisions_enabled'] = true;
	}
	$source = array(
		'type'              => 'integer',
		'single'            => true,
		'default'           => 0,
		'show_in_rest'      => true,
		'sanitize_callback' => 'absint',
		'auth_callback'     => 'wpbruecke_source_auth',
		'description'       => 'The live post a draft copy changes.',
	);
	$applied = array(
		'type'          => 'integer',
		'single'        => true,
		'default'       => 0,
		'show_in_rest'  => true,
		'auth_callback' => '__return_false',
		'description'   => 'When the review screen applied this draft copy (Unix time).',
	);
	$seo_plugin = wpbruecke_seo_plugin();
	$seo_key    = null;
	if ( $seo_plugin ) {
		$keys    = wpbruecke_seo_plugin_keys();
		$seo_key = $keys[ $seo_plugin ];
	}
	foreach ( wpbruecke_seo_post_types() as $type ) {
		register_post_meta( $type, '_wpbruecke_description', array_merge( $text, array( 'description' => 'Meta description (WPBrücke).' ) ) );
		register_post_meta( $type, '_wpbruecke_title', array_merge( $text, array( 'description' => 'SEO title (WPBrücke).' ) ) );
		register_post_meta( $type, '_wpbruecke_source', $source );
		register_post_meta( $type, '_wpbruecke_applied', $applied );
		if ( $seo_key && ! registered_meta_key_exists( 'post', $seo_key, $type ) ) {
			$plugin_field = $text;
			unset( $plugin_field['default'], $plugin_field['revisions_enabled'] );
			register_post_meta( $type, $seo_key, $plugin_field );
		}
	}
}
add_action( 'init', 'wpbruecke_register_meta' );

/**
 * The singular post the visitor sees, or 0.
 *
 * @return int
 */
function wpbruecke_seo_current_id() {
	if ( ! is_singular() ) {
		return 0;
	}
	return (int) get_queried_object_id();
}

/**
 * Collect basic Open Graph tags for the current front-end view.
 *
 * @return array<string, string>
 */
function wpbruecke_seo_og_tags() {
	if ( wpbruecke_seo_has_external_plugin() ) {
		return array();
	}
	$id = wpbruecke_seo_current_id();
	if ( $id > 0 ) {
		$post = get_post( $id );
		if ( ! $post ) {
			return array();
		}
		$title = trim( (string) get_post_meta( $id, '_wpbruecke_title', true ) );
		if ( '' === $title ) {
			$title = trim( (string) get_the_title( $post ) );
		}
		if ( '' === $title ) {
			$title = (string) get_bloginfo( 'name' );
		}
		$description = trim( (string) get_post_meta( $id, '_wpbruecke_description', true ) );
		if ( '' === $description && '' !== trim( (string) $post->post_excerpt ) ) {
			$description = trim( wp_strip_all_tags( (string) $post->post_excerpt ) );
		}
		if ( '' === $description ) {
			$description = trim( (string) get_bloginfo( 'description' ) );
		}
		$url   = (string) get_permalink( $post );
		$type  = ( 'post' === $post->post_type ) ? 'article' : 'website';
		$image = (string) get_the_post_thumbnail_url( $post, 'full' );
		if ( '' === $image ) {
			$image = (string) get_site_icon_url();
		}
	} elseif ( is_front_page() || is_home() ) {
		$title       = trim( (string) get_bloginfo( 'name' ) );
		$description = trim( (string) get_bloginfo( 'description' ) );
		$url         = (string) home_url( '/' );
		$type        = 'website';
		$image       = (string) get_site_icon_url();
	} else {
		return array();
	}

	$tags = array(
		'og:title'  => $title,
		'og:url'    => $url,
		'og:type'   => $type,
		'og:locale' => (string) get_locale(),
	);
	if ( '' !== $description ) {
		$tags['og:description'] = $description;
	}
	if ( '' !== $image ) {
		$tags['og:image'] = $image;
	}
	return $tags;
}

/**
 * Print meta description and basic Open Graph tags in the head (only without an SEO plugin).
 */
function wpbruecke_seo_head() {
	if ( wpbruecke_seo_has_external_plugin() ) {
		return;
	}
	$id = wpbruecke_seo_current_id();
	if ( $id > 0 ) {
		$description = trim( (string) get_post_meta( $id, '_wpbruecke_description', true ) );
		if ( '' !== $description ) {
			echo '<meta name="description" content="' . esc_attr( $description ) . '" />' . "\n";
		}
	}
	foreach ( wpbruecke_seo_og_tags() as $property => $content ) {
		if ( '' === $content ) {
			continue;
		}
		$val = ( 'og:url' === $property || 'og:image' === $property ) ? esc_url( $content ) : esc_attr( $content );
		echo '<meta property="' . esc_attr( $property ) . '" content="' . $val . '" />' . "\n";
	}
}
add_action( 'wp_head', 'wpbruecke_seo_head', 1 );

/**
 * Use the SEO title as the document title (only without an SEO plugin, only on singular views).
 *
 * @param string $title Title from earlier filters.
 * @return string
 */
function wpbruecke_seo_document_title( $title ) {
	if ( wpbruecke_seo_has_external_plugin() ) {
		return $title;
	}
	$id = wpbruecke_seo_current_id();
		if ( ! $id ) {
		return $title;
	}
	$seo_title = trim( (string) get_post_meta( $id, '_wpbruecke_title', true ) );
	return '' === $seo_title ? $title : $seo_title;
}
add_filter( 'pre_get_document_title', 'wpbruecke_seo_document_title', 20 );

/**
 * Meta keys Apply copies from a draft copy onto its live post.
 *
 * @return string[]
 */
function wpbruecke_seo_copy_keys() {
	return array(
		'_wpbruecke_description',
		'_wpbruecke_title',
		'_yoast_wpseo_metadesc',
		'_yoast_wpseo_title',
		'rank_math_description',
		'rank_math_title',
		'_seopress_titles_desc',
		'_seopress_titles_title',
	);
}
