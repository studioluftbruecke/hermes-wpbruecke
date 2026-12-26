<?php
/**
 * The review screen: wp-admin/admin.php?page=wpbruecke-review(&post=<id>).
 *
 * Shows a post (or a draft copy beside the live post it changes) AND the site change set
 * staged by Hermes. Every button is a POST to admin-post.php with a nonce and acts with the
 * logged-in person's own capabilities per line; nothing changes on GET. Hermes only links here.
 *
 * Cross-lane seam 1 (M-G2 / R19): when applying a staged page copy, also copies `_generate-*`
 * post meta from the staged copy onto the live post.
 *
 * @package WPBrueckeConnector
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

/**
 * Register the hidden admin page (no menu entry; the desk and the row links open it).
 */
function wpbruecke_review_menu() {
	add_submenu_page(
		'',
		__( 'WPBrücke review', 'wpbruecke-connector' ),
		__( 'WPBrücke review', 'wpbruecke-connector' ),
		'edit_posts',
		'wpbruecke-review',
		'wpbruecke_review_render'
	);
}
add_action( 'admin_menu', 'wpbruecke_review_menu' );

/**
 * A "Review" row link on drafts and draft copies in the post and page lists.
 *
 * @param string[] $actions Row actions.
 * @param WP_Post  $post    Post.
 * @return string[]
 */
function wpbruecke_review_row_action( $actions, $post ) {
	$is_copy = (int) get_post_meta( $post->ID, '_wpbruecke_source', true ) > 0;
	if ( ( $is_copy || in_array( $post->post_status, wpbruecke_preview_statuses(), true ) ) && current_user_can( 'edit_post', $post->ID ) ) {
		$actions['wpbruecke_review'] = '<a href="' . esc_url( wpbruecke_review_url( $post->ID ) ) . '">' . esc_html__( 'Review', 'wpbruecke-connector' ) . '</a>';
	}
	return $actions;
}
add_filter( 'post_row_actions', 'wpbruecke_review_row_action', 10, 2 );
add_filter( 'page_row_actions', 'wpbruecke_review_row_action', 10, 2 );

/**
 * The verbs of the review screen.
 *
 * @return string[]
 */
function wpbruecke_review_verbs() {
	return array( 'publish', 'schedule', 'apply', 'legal_confirm' );
}

/**
 * Nonce action for one verb and post.
 *
 * @param string $verb    Verb.
 * @param int    $post_id Post ID (0 for brand).
 * @return string
 */
function wpbruecke_review_nonce_action( $verb, $post_id ) {
	return 'wpbruecke_review_' . $verb . '_' . (int) $post_id;
}

/**
 * Nonce action for a change-set action (apply, undo, discard).
 *
 * @param string $verb Verb.
 * @return string
 */
function wpbruecke_changeset_nonce_action( $verb ) {
	return 'wpbruecke_changeset_' . $verb;
}

/**
 * Notices the screen shows after a redirect (code => [type, text]).
 *
 * @return array<string,array>
 */
function wpbruecke_review_notices() {
	return array(
		'published'      => array( 'success', __( 'Published.', 'wpbruecke-connector' ) ),
		'scheduled'      => array( 'success', __( 'Scheduled.', 'wpbruecke-connector' ) ),
		'applied'        => array( 'success', __( 'The copy was applied to the live post (a revision keeps the old version) and the copy moved to the trash.', 'wpbruecke-connector' ) ),
		'cs_applied'     => array( 'success', __( 'Selected site changes were applied.', 'wpbruecke-connector' ) ),
		'cs_partial'     => array( 'warning', __( 'Some site changes were applied; others were skipped (conflict, missing capability, or error).', 'wpbruecke-connector' ) ),
		'cs_undone'      => array( 'success', __( 'The last apply was undone.', 'wpbruecke-connector' ) ),
		'cs_undone_part' => array( 'warning', __( 'Undo restored only some lines. The others are still as they were, and Undo can try them again:', 'wpbruecke-connector' ) ),
		'cs_undone_none' => array( 'error', __( 'Undo restored nothing. These lines are still as they were, and Undo can try them again:', 'wpbruecke-connector' ) ),
		'cs_busy'        => array( 'error', __( 'Another change to the staged lines is still running, so nothing was done. Try again in a few seconds.', 'wpbruecke-connector' ) ),
		'cs_discarded'   => array( 'success', __( 'Staged changes were discarded.', 'wpbruecke-connector' ) ),
		'cs_dep_missing' => array( 'error', __( 'Selected changes depend on unselected staged lines. Select the dependencies too or use Apply all.', 'wpbruecke-connector' ) ),
		'cs_changed'     => array( 'error', __( 'The staged changes were updated after you opened this screen, so nothing was done. Review them again, then click the button.', 'wpbruecke-connector' ) ),
		'cs_undo_changed' => array( 'error', __( 'The list of applied changes is another one since you opened this screen, so nothing was undone. Look at it again, then click Undo.', 'wpbruecke-connector' ) ),
		'cs_nothing'     => array( 'error', __( 'There are no staged changes to apply.', 'wpbruecke-connector' ) ),
		'cs_no_undo'     => array( 'error', __( 'There is no applied change set to undo.', 'wpbruecke-connector' ) ),
		'denied'         => array( 'error', __( 'Your WordPress user is not allowed to do this.', 'wpbruecke-connector' ) ),
		'bad_date'       => array( 'error', __( 'Pick a date and time in the future.', 'wpbruecke-connector' ) ),
		'post_changed'   => array( 'error', __( 'This draft, or the live page it belongs to, was changed after you opened this screen, so nothing was done. Look at it again, then click the button.', 'wpbruecke-connector' ) ),
		'not_draft'      => array( 'error', __( 'This post is already published.', 'wpbruecke-connector' ) ),
		'no_source'      => array( 'error', __( 'The live post of this copy no longer exists.', 'wpbruecke-connector' ) ),
		'failed'         => array( 'error', __( 'WordPress refused the change.', 'wpbruecke-connector' ) ),
		'live_changed'    => array( 'error', __( 'The live page changed since this copy was staged, so the copy was not applied. Stage the change again so nobody\'s edit is lost.', 'wpbruecke-connector' ) ),
		'kses_stripped'   => array( 'error', __( 'WordPress would strip HTML from this page for your user, so the copy was not applied. A user who may post unfiltered HTML applies it.', 'wpbruecke-connector' ) ),
		'legal_skeleton'  => array( 'error', __( 'This page is still a legal skeleton marked "needs your legal text". Paste your legal text and click "My legal text is in" before publishing.', 'wpbruecke-connector' ) ),
		'legal_confirmed' => array( 'success', __( 'Legal skeleton marker removed. You can now review and publish this page.', 'wpbruecke-connector' ) ),
	);
}

/**
 * Store a short user-scoped detail notice for the next render (60 s TTL).
 *
 * @param string $detail Plain detail text.
 */
function wpbruecke_review_set_detail( $detail ) {
	$uid = get_current_user_id();
	if ( $uid > 0 && '' !== trim( (string) $detail ) ) {
		set_transient( 'wpbruecke_review_detail_' . $uid, (string) $detail, 60 );
	}
}

/**
 * Consume the user-scoped detail notice if any.
 *
 * @return string
 */
function wpbruecke_review_pop_detail() {
	$uid = get_current_user_id();
	if ( $uid <= 0 ) {
		return '';
	}
	$key = 'wpbruecke_review_detail_' . $uid;
	$val = get_transient( $key );
	if ( false !== $val ) {
		delete_transient( $key );
		return (string) $val;
	}
	return '';
}

/**
 * Redirect back to the screen with a notice code, then stop.
 *
 * @param int    $post_id Post ID.
 * @param string $code    Notice code.
 */
function wpbruecke_review_redirect( $post_id, $code ) {
	wp_safe_redirect( add_query_arg( 'wpb_notice', $code, wpbruecke_review_url( $post_id ) ) );
	exit;
}

/**
 * Post type label for display.
 *
 * @param WP_Post $post Post.
 * @return string
 */
function wpbruecke_review_type_label( $post ) {
	$type = get_post_type_object( $post->post_type );
	return $type ? $type->labels->singular_name : $post->post_type;
}

/**
 * Whether the current user may publish posts of this post's type.
 *
 * @param WP_Post $post Post.
 * @return bool
 */
function wpbruecke_review_can_publish( $post ) {
	$type = get_post_type_object( $post->post_type );
	return $type && current_user_can( $type->cap->publish_posts ) && current_user_can( 'edit_post', $post->ID );
}

/**
 * Hash of what applying a copy overwrites on its live post: text, featured image, SEO fields, GeneratePress
 * page settings and an Elementor layout. The prefix tells it from hashes made of filtered values.
 *
 * @param WP_Post    $post   Post.
 * @param array|null $stored Its meta rows when they are read already.
 * @return string
 */
function wpbruecke_review_fingerprint( $post, $stored = null ) {
	$keys = array_merge( wpbruecke_seo_copy_keys(), array( '_thumbnail_id', '_elementor_data' ) );
	$meta = array();
	foreach ( null === $stored ? wpbruecke_stored_meta( $post->ID ) : $stored as $key => $values ) {
		if ( in_array( $key, $keys, true ) || 0 === strpos( (string) $key, '_generate-' ) ) {
			$meta[ $key ] = $values;
		}
	}
	return 'stored-' . wpbruecke_changeset_hash( array( $post->post_title, $post->post_content, $post->post_excerpt, $meta ) );
}

/**
 * Hash of what a button on a post's screen does: what the post holds, where it goes live, and for a copy
 * which live post it changes and what that one holds. Every button carries it, and a click does nothing when
 * it is another one by then.
 *
 * @param WP_Post    $post   Post.
 * @param array|null $stored Its meta rows when they are read already.
 * @return string
 */
function wpbruecke_review_seen( $post, $stored = null ) {
	$meta   = array();
	$stored = null === $stored ? wpbruecke_stored_meta( $post->ID ) : $stored;
	foreach ( $stored as $key => $values ) {
		if ( '_wp_page_template' === $key || ( 0 === strpos( (string) $key, '_elementor' ) && ! wpbruecke_elementor_is_cache_key( $key ) ) ) {
			$meta[ $key ] = $values;
		}
	}
	$source = isset( $stored['_wpbruecke_source'][0] ) ? (int) $stored['_wpbruecke_source'][0] : 0;
	$live   = $source ? get_post( $source ) : null;
	return wpbruecke_changeset_hash(
		array(
			wpbruecke_review_fingerprint( $post, $stored ),
			array( $post->post_type, $post->post_name, $post->post_password, (int) $post->post_parent ),
			$meta,
			$source,
			$live ? array( $live->post_type, $live->post_status, wpbruecke_review_fingerprint( $live ) ) : null,
		)
	);
}

/**
 * Record what the live post looked like when a copy of it was staged. The copy names its live post through
 * post meta (over REST or from the Elementor route), so this runs whoever stages.
 *
 * @param int    $meta_id Meta row ID.
 * @param int    $copy_id Copy.
 * @param string $key     Meta key.
 * @param mixed  $value   Live post ID.
 */
function wpbruecke_review_record_base( $meta_id, $copy_id, $key, $value ) {
	$live = '_wpbruecke_source' === $key && (int) $value > 0 ? get_post( (int) $value ) : null;
	if ( $live ) {
		update_post_meta( $copy_id, '_wpbruecke_base', wpbruecke_review_fingerprint( $live ) );
	}
}
add_action( 'added_post_meta', 'wpbruecke_review_record_base', 10, 4 );
add_action( 'updated_post_meta', 'wpbruecke_review_record_base', 10, 4 );

/**
 * Whether the live post changed since the copy was staged. A copy without a hash of the stored values, from an
 * older connector, counts as outdated when the live post was saved after it.
 *
 * @param WP_Post $copy Copy.
 * @param WP_Post $live Live post.
 * @return bool
 */
function wpbruecke_review_live_changed( $copy, $live ) {
	$base = (string) get_post_meta( $copy->ID, '_wpbruecke_base', true );
	return 0 === strpos( $base, 'stored-' )
		? ! hash_equals( $base, wpbruecke_review_fingerprint( $live ) )
		: $live->post_modified_gmt > $copy->post_modified_gmt;
}

/**
 * Open a form to admin-post.php for one verb.
 *
 * @param string $verb    Verb.
 * @param int    $post_id Post ID.
 */
function wpbruecke_review_form_open( $verb, $post_id ) {
	echo '<form method="post" action="' . esc_url( admin_url( 'admin-post.php' ) ) . '" style="display:inline-block;margin:0 12px 12px 0;">';
	echo '<input type="hidden" name="action" value="' . esc_attr( 'wpbruecke_review_' . $verb ) . '" />';
	echo '<input type="hidden" name="post" value="' . esc_attr( (string) (int) $post_id ) . '" />';
	echo '<input type="hidden" name="seen" value="' . esc_attr( wpbruecke_review_seen( get_post( $post_id ) ) ) . '" />';
	wp_nonce_field( wpbruecke_review_nonce_action( $verb, $post_id ) );
}

/**
 * One post's summary rows.
 *
 * @param WP_Post $post Post.
 */
function wpbruecke_review_post_box( $post ) {
	$status = get_post_status_object( $post->post_status );
	echo '<table class="widefat striped" style="max-width:720px"><tbody>';
	echo '<tr><th scope="row">' . esc_html__( 'Title', 'wpbruecke-connector' ) . '</th><td>' . esc_html( get_the_title( $post ) ) . '</td></tr>';
	echo '<tr><th scope="row">' . esc_html__( 'Type', 'wpbruecke-connector' ) . '</th><td>' . esc_html( wpbruecke_review_type_label( $post ) ) . '</td></tr>';
	echo '<tr><th scope="row">' . esc_html__( 'Status', 'wpbruecke-connector' ) . '</th><td>' . esc_html( $status ? $status->label : $post->post_status ) . '</td></tr>';
	echo '<tr><th scope="row">' . esc_html__( 'Last saved', 'wpbruecke-connector' ) . '</th><td>' . esc_html( get_the_modified_date( '', $post ) . ' ' . get_the_modified_time( '', $post ) ) . '</td></tr>';
	echo '<tr><th scope="row">' . esc_html__( 'Open', 'wpbruecke-connector' ) . '</th><td>';
	if ( 'publish' === $post->post_status ) {
		echo '<a href="' . esc_url( get_permalink( $post ) ) . '" target="_blank" rel="noopener">' . esc_html__( 'View live', 'wpbruecke-connector' ) . '</a>';
	} else {
		$link = wpbruecke_preview_link( $post );
		if ( ! is_wp_error( $link ) ) {
			echo '<a href="' . esc_url( $link['url'] ) . '" target="_blank" rel="noopener">' . esc_html__( 'Preview', 'wpbruecke-connector' ) . '</a>';
		}
	}
	if ( current_user_can( 'edit_post', $post->ID ) ) {
		echo ' · <a href="' . esc_url( get_edit_post_link( $post->ID ) ) . '">' . esc_html__( 'Edit', 'wpbruecke-connector' ) . '</a>';
	}
	echo '</td></tr></tbody></table>';
}

/**
 * Format a before/after value safely for display on the review screen.
 *
 * @param mixed $val Value.
 * @return string
 */
function wpbruecke_review_format_value( $val ) {
	if ( null === $val || '' === $val ) {
		return '(empty)';
	}
	if ( is_bool( $val ) ) {
		return $val ? 'true' : 'false';
	}
	if ( is_scalar( $val ) ) {
		return (string) $val;
	}
	$encoded = wp_json_encode( $val );
	return is_string( $encoded ) ? $encoded : '(value)';
}

/**
 * One named part of a line, escaped.
 *
 * @param string $name Name.
 * @param mixed  $part Value.
 */
function wpbruecke_review_op_part( $name, $part ) {
	$text = is_string( $part ) ? $part : wp_json_encode( $part, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE );
	echo '<p style="margin:6px 0 2px;">' . esc_html( $name ) . '</p><pre style="margin:0;max-height:320px;overflow:auto;white-space:pre-wrap;word-break:break-word;">' . esc_textarea( (string) $text ) . '</pre>'; // esc_html() would show &#10; as a line break.
}

/**
 * The parts of a value, each with what it takes away when it is empty.
 *
 * @param array $value Value (names to parts).
 * @param mixed $now   What the site has now under the same names.
 */
function wpbruecke_review_op_parts( $value, $now ) {
	foreach ( $value as $name => $part ) {
		$there = is_array( $now ) && isset( $now[ $name ] ) ? $now[ $name ] : null;
		if ( null !== $part && '' !== $part && array() !== $part ) {
			wpbruecke_review_op_part( $name, $part );
			if ( is_array( $part ) && is_string( key( $part ) ) ) {
				wpbruecke_review_op_parts( array_filter( $part, function ( $v ) { return '' === $v || array() === $v; } ), $there );
			}
		} elseif ( ! empty( $there ) ) {
			/* translators: %s: name of a field */
			wpbruecke_review_op_part( sprintf( __( '%s: empty. Apply removes what is there now:', 'wpbruecke-connector' ), $name ), $there );
		}
	}
}

/**
 * Everything one line writes, escaped, and what it replaces or removes. Unfolded when it holds markup.
 *
 * @param array $op Op.
 */
function wpbruecke_review_op_details( $op ) {
	$value = $op['value'];
	$now   = $op['base']['value'];
	if ( ! is_array( $value ) ) {
		if ( ! $op['markup'] ) {
			return; // Before and After show it in full.
		}
		$value = array( 'value' => $value );
	} elseif ( array_keys( $value ) === range( 0, count( $value ) - 1 ) ) {
		$value = array( 'value' => $value );
	}
	echo '<details' . ( $op['markup'] ? ' open' : '' ) . '><summary>' . esc_html__( 'Everything this line writes', 'wpbruecke-connector' ) . '</summary>';
	wpbruecke_review_op_parts( $value, $now );
	if ( ! empty( $now['content'] ) && in_array( $op['kind'], array( 'gp_element', 'gb_overlay' ), true ) ) {
		if ( ! isset( $value['content'] ) ) {
			echo '<p>' . esc_html__( 'content stays as it is.', 'wpbruecke-connector' ) . '</p>';
		} elseif ( '' !== $value['content'] && $value['content'] !== $now['content'] ) {
			wpbruecke_review_op_part( __( 'content on the site now', 'wpbruecke-connector' ), $now['content'] );
		}
	}
	echo '</details>';
}

/**
 * Render the staged site change-set section (replaces 0.5.0 brand box).
 */
function wpbruecke_review_changeset_section() {
	if ( ! function_exists( 'wpbruecke_changeset_get' ) ) {
		return;
	}
	$cs        = wpbruecke_changeset_get();
	$ops       = isset( $cs['ops'] ) && is_array( $cs['ops'] ) ? $cs['ops'] : array();
	$snapshots = isset( $cs['snapshots'] ) && is_array( $cs['snapshots'] ) ? $cs['snapshots'] : array();

	$active_ops = array();
	foreach ( $ops as $op ) {
		if ( in_array( $op['state'], array( 'staged', 'conflict', 'failed' ), true ) ) {
			$active_ops[] = $op;
		}
	}
	if ( empty( $active_ops ) && empty( $snapshots ) ) {
		return;
	}

	echo '<h2>' . esc_html__( 'Staged site changes', 'wpbruecke-connector' ) . '</h2>';

	if ( ! empty( $active_ops ) ) {
		$sorted = wpbruecke_changeset_sort_ops( $active_ops );
		if ( ! is_wp_error( $sorted ) ) {
			$active_ops = $sorted;
		}

		// Preview link for staged ops.
		if ( function_exists( 'wpbruecke_changeset_preview_link' ) && ! empty( $cs['set_hash'] ) ) {
			$plink = wpbruecke_changeset_preview_link();
			if ( ! is_wp_error( $plink ) && ! empty( $plink['url'] ) ) {
				echo '<p><a class="button" href="' . esc_url( $plink['url'] ) . '" target="_blank" rel="noopener">' . esc_html__( 'Preview staged site changes', 'wpbruecke-connector' ) . '</a></p>';
			}
		}

		echo '<form method="post" action="' . esc_url( admin_url( 'admin-post.php' ) ) . '">';
		echo '<input type="hidden" name="action" value="wpbruecke_changeset_apply" />';
		echo '<input type="hidden" name="set_hash" value="' . esc_attr( $cs['set_hash'] ) . '" />';
		wp_nonce_field( wpbruecke_changeset_nonce_action( 'apply' ) );

		echo '<table class="widefat striped" style="max-width:1040px;margin-bottom:12px;">';
		echo '<thead><tr>';
		echo '<th style="width:28px"></th>';
		echo '<th>' . esc_html__( 'Change', 'wpbruecke-connector' ) . '</th>';
		echo '<th>' . esc_html__( 'Before', 'wpbruecke-connector' ) . '</th>';
		echo '<th>' . esc_html__( 'After', 'wpbruecke-connector' ) . '</th>';
		echo '<th>' . esc_html__( 'Notes', 'wpbruecke-connector' ) . '</th>';
		echo '</tr></thead><tbody>';

		$any_applicable = false;
		foreach ( $active_ops as $op ) {
			$needs        = isset( $op['needs'] ) && is_array( $op['needs'] ) ? $op['needs'] : array();
			$missing_caps = wpbruecke_changeset_missing_caps( $needs );
			$is_conflict  = ! empty( $op['live_changed'] ) || 'conflict' === $op['state'];
			$disabled     = ! empty( $missing_caps ) || $is_conflict;
			if ( ! $disabled && 'staged' === $op['state'] ) {
				$any_applicable = true;
			}
			$row_style = $disabled ? ' style="opacity:0.6;background:#f6f7f7;"' : '';
			echo '<tr data-op-id="' . esc_attr( $op['id'] ) . '"' . $row_style . '>';
			echo '<td><input type="checkbox" name="ops[]" value="' . esc_attr( $op['id'] ) . '"' . ( $disabled ? ' disabled="disabled"' : ' checked="checked"' ) . ' /></td>';
			echo '<td><strong>' . esc_html( $op['words'] ) . '</strong><br /><small>' . esc_html( $op['kind'] . ( '' !== $op['key'] ? '.' . $op['key'] : '' ) ) . '</small>';
			wpbruecke_review_op_details( $op );
			echo '</td>';
			$ba     = isset( $op['before_after'] ) && is_array( $op['before_after'] ) ? $op['before_after'] : array();
			$before = isset( $ba['before'] ) ? wpbruecke_review_format_value( $ba['before'] ) : '';
			$after  = isset( $ba['after'] ) ? wpbruecke_review_format_value( $ba['after'] ) : '';
			if ( 'identity' === $op['kind'] && in_array( $op['key'], array( 'blogname', 'blogdescription' ), true ) ) {
				$before = wp_specialchars_decode( $before, ENT_QUOTES ); // WordPress stores these two encoded.
			}
			$is_bank = ( 'wc_offline_payment' === $op['kind'] );
			echo '<td><code>' . esc_textarea( $before ) . '</code></td>';
			if ( $is_bank ) {
				echo '<td><div style="padding:6px;border:2px solid #d63638;background:#fff;">' . esc_textarea( $after ) . '</div></td>';
			} else {
				echo '<td><code>' . esc_textarea( $after ) . '</code></td>';
			}
			$notes = array();
			if ( $is_conflict ) {
				$notes[] = '<span style="color:#d63638;">' . esc_html__( 'changed on the site since Hermes staged this', 'wpbruecke-connector' ) . '</span>';
			}
			if ( ! empty( $missing_caps ) ) {
				$notes[] = '<span>' . esc_html( sprintf( 'Needs capability: %s', implode( ', ', $missing_caps ) ) ) . '</span>';
			}
			if ( $op['contains'] ) {
				/* translators: %s: list such as "a script, an event handler" */
				$notes[] = '<strong style="color:#d63638;">' . esc_html( sprintf( __( 'Contains %s. Apply puts it on the site with your rights: read it first.', 'wpbruecke-connector' ), implode( ', ', $op['contains'] ) ) ) . '</strong>';
			}
			if ( $op['markup'] ) {
				$notes[] = '<span>' . esc_html__( 'This line holds markup. The check for scripts looks for common ways only, so read the markup itself.', 'wpbruecke-connector' ) . '</span>';
			}
			if ( ! empty( $op['filtered'] ) ) {
				$cleaned = __( 'WordPress cleaned this markup when it was staged.', 'wpbruecke-connector' );
				if ( ! empty( $op['removed'] ) ) {
					/* translators: %s: list such as "<svg>, onclick" */
					$cleaned .= ' ' . sprintf( __( 'It removed: %s.', 'wpbruecke-connector' ), implode( ', ', $op['removed'] ) );
				} else {
					$cleaned .= ' ' . __( 'It changed some characters or values.', 'wpbruecke-connector' );
				}
				$notes[] = '<span>' . esc_html( $cleaned ) . '</span>';
			}
			if ( isset( $op['undo'] ) && 'not_lossless' === $op['undo'] ) {
				$notes[] = '<span>' . esc_html__( 'Undo is not lossless', 'wpbruecke-connector' ) . '</span>';
			}
			$op_warning = ! empty( $op['warning'] ) ? (string) $op['warning'] : '';
			if ( 'gp_element' === $op['kind'] && ( ! defined( 'DISALLOW_FILE_EDIT' ) || ! DISALLOW_FILE_EDIT ) ) {
				if ( '' === $op_warning || false === strpos( $op_warning, 'DISALLOW_FILE_EDIT' ) ) {
					$dfe_msg    = __( "DISALLOW_FILE_EDIT is not set in wp-config.php. While GP Elements is active, any user with unfiltered_html who can edit a Hook element can run PHP. Add define( 'DISALLOW_FILE_EDIT', true ); to wp-config.php.", 'wpbruecke-connector' );
					$op_warning = '' !== $op_warning ? ( $op_warning . ' ' . $dfe_msg ) : $dfe_msg;
				}
			}
			if ( '' !== $op_warning ) {
				$notes[] = '<span class="wpb-op-warning" style="color:#996800;font-weight:600;">' . esc_html( $op_warning ) . '</span>';
			}
			if ( ! empty( $op['depends_on'] ) ) {
				$notes[] = '<span>' . esc_html( sprintf( 'Depends on: %s', implode( ', ', (array) $op['depends_on'] ) ) ) . '</span>';
			}
			if ( 'failed' === $op['state'] && ! empty( $op['error'] ) ) {
				$notes[] = '<span style="color:#d63638;">' . esc_html( (string) $op['error'] ) . '</span>';
			}
			echo '<td>' . implode( '<br />', $notes ) . '</td>';
			echo '</tr>';
		}
		echo '</tbody></table>';

		if ( $any_applicable ) {
			echo '<p>';
			echo '<button type="submit" name="mode" value="all" class="button button-primary" style="margin-right:8px;">' . esc_html__( 'Apply all', 'wpbruecke-connector' ) . '</button>';
			echo '<button type="submit" name="mode" value="selected" class="button" style="margin-right:8px;">' . esc_html__( 'Apply selected', 'wpbruecke-connector' ) . '</button>';
			echo '</p>';
		} else {
			echo '<p>' . esc_html__( 'No staged lines can be applied with your current user rights (or all lines have live conflicts).', 'wpbruecke-connector' ) . '</p>';
		}
		echo '</form>';

		echo '<form method="post" action="' . esc_url( admin_url( 'admin-post.php' ) ) . '" style="display:inline-block;margin:0 12px 12px 0;">';
		echo '<input type="hidden" name="action" value="wpbruecke_changeset_discard" />';
		echo '<input type="hidden" name="set_hash" value="' . esc_attr( $cs['set_hash'] ) . '" />';
		wp_nonce_field( wpbruecke_changeset_nonce_action( 'discard' ) );
		submit_button( __( 'Discard staged changes', 'wpbruecke-connector' ), 'secondary', 'submit', false );
		echo '</form>';
	}

	if ( ! empty( $snapshots ) ) {
		$last = $snapshots[ count( $snapshots ) - 1 ];
		echo '<h3>' . esc_html__( 'Applied change sets', 'wpbruecke-connector' ) . '</h3>';
		echo '<p>' . esc_html(
			sprintf(
				'Last apply (%s): %d operation(s). Earlier stacked applies: %d.',
				$last['at'],
				count( (array) $last['ops'] ),
				max( 0, count( $snapshots ) - 1 )
			)
		) . '</p>';
		$words = array_column( $ops, 'words', 'id' );
		$left  = array();
		foreach ( (array) $last['ops'] as $op_id ) {
			$left[] = isset( $words[ $op_id ] ) ? $words[ $op_id ] : $op_id;
		}
		echo '<p>' . esc_html(
			sprintf(
				$last['tried']
					/* translators: %s: names of lines */
					? __( 'Not undone yet: %s. Undo tries them again; when that is still not possible it goes on to the apply before.', 'wpbruecke-connector' )
					/* translators: %s: names of lines */
					: __( 'Undo restores: %s.', 'wpbruecke-connector' ),
				implode( '; ', $left )
			)
		) . '</p>';
		echo '<form method="post" action="' . esc_url( admin_url( 'admin-post.php' ) ) . '" style="display:inline-block;margin:0 12px 12px 0;">';
		echo '<input type="hidden" name="action" value="wpbruecke_changeset_undo" />';
		echo '<input type="hidden" name="undo_hash" value="' . esc_attr( wpbruecke_changeset_undo_hash( $snapshots ) ) . '" />';
		wp_nonce_field( wpbruecke_changeset_nonce_action( 'undo' ) );
		submit_button( __( 'Undo last apply', 'wpbruecke-connector' ), 'secondary', 'submit', false );
		echo '</form>';
	}
}

/**
 * GET: render the screen. Changes nothing.
 */
function wpbruecke_review_render() {
	if ( ! current_user_can( 'edit_posts' ) ) {
		wp_die( esc_html__( 'You are not allowed to review posts.', 'wpbruecke-connector' ), 403 );
	}
	// phpcs:disable WordPress.Security.NonceVerification.Recommended -- read-only screen.
	$post_id = isset( $_GET['post'] ) ? absint( wp_unslash( $_GET['post'] ) ) : 0;
	$notice  = isset( $_GET['wpb_notice'] ) ? sanitize_key( wp_unslash( $_GET['wpb_notice'] ) ) : '';
	// phpcs:enable
	echo '<div class="wrap">';
	echo '<h1>' . esc_html__( 'WPBrücke review', 'wpbruecke-connector' ) . '</h1>';
	$notices = wpbruecke_review_notices();
	$detail  = wpbruecke_review_pop_detail();
	if ( isset( $notices[ $notice ] ) ) {
		echo '<div class="notice notice-' . esc_attr( $notices[ $notice ][0] ) . '"><p>' . esc_html( $notices[ $notice ][1] );
		if ( '' !== $detail ) {
			echo ' ' . esc_html( $detail );
		}
		echo '</p></div>';
	}
	echo '<p>' . esc_html__( 'Every button here acts with your own WordPress user and its rights. Nothing changes until you click.', 'wpbruecke-connector' ) . '</p>';

	$post = $post_id ? get_post( $post_id ) : null;
	if ( $post_id && ( ! $post || ! current_user_can( 'edit_post', $post->ID ) ) ) {
		echo '<p>' . esc_html__( 'This post does not exist or you cannot edit it.', 'wpbruecke-connector' ) . '</p>';
		$post = null;
	}
	if ( $post ) {
		$source_id = (int) get_post_meta( $post->ID, '_wpbruecke_source', true );
		$source    = $source_id ? get_post( $source_id ) : null;
		if ( $source_id && 'trash' !== $post->post_status ) {
			echo '<div style="display:flex;gap:24px;flex-wrap:wrap">';
			echo '<div style="flex:1;min-width:320px"><h2>' . esc_html__( 'Draft copy', 'wpbruecke-connector' ) . '</h2>';
			wpbruecke_review_post_box( $post );
			echo '</div><div style="flex:1;min-width:320px"><h2>' . esc_html__( 'Live post it changes', 'wpbruecke-connector' ) . '</h2>';
			if ( $source && 'trash' !== $source->post_status ) {
				wpbruecke_review_post_box( $source );
			} else {
				echo '<p>' . esc_html__( 'The live post no longer exists.', 'wpbruecke-connector' ) . '</p>';
			}
			echo '</div></div>';
			if ( $source && 'trash' !== $source->post_status ) {
				if ( ! wpbruecke_review_is_elementor_copy( $post ) && wpbruecke_review_live_changed( $post, $source ) ) {
					echo '<div class="notice notice-warning inline"><p>' . esc_html__( 'The live page changed since this copy was staged. Applying the copy would undo that change, so Apply is not offered. Ask Hermes to stage the change again from the live page.', 'wpbruecke-connector' ) . '</p></div>';
				} elseif ( current_user_can( 'edit_post', $source->ID ) && current_user_can( 'delete_post', $post->ID ) ) {
					echo '<p>';
					wpbruecke_review_form_open( 'apply', $post->ID );
					submit_button( __( 'Apply copy to live post', 'wpbruecke-connector' ), 'primary', 'submit', false );
					echo '</form></p>';
				} else {
					echo '<p>' . esc_html__( 'Your user cannot edit the live post, so Apply is not offered.', 'wpbruecke-connector' ) . '</p>';
				}
			}
		} else {
			wpbruecke_review_post_box( $post );
			$is_legal_skeleton = function_exists( 'wpbruecke_is_legal_skeleton' ) && wpbruecke_is_legal_skeleton( $post->ID );
			if ( $is_legal_skeleton ) {
				echo '<div class="notice notice-error wpbruecke-legal-skeleton-warning" style="max-width:720px;margin:16px 0;">';
				echo '<p><strong>' . esc_html__( 'Blocking go-live warning: legal skeleton (needs your legal text).', 'wpbruecke-connector' ) . '</strong> ';
				echo esc_html__( 'This page carries noindex,nofollow and cannot be published until you paste your finished legal text and confirm below.', 'wpbruecke-connector' ) . '</p>';
				$can_confirm_legal = ( 'page' === $post->post_type ) ? current_user_can( 'edit_page', $post->ID ) : current_user_can( 'edit_post', $post->ID );
				if ( $can_confirm_legal ) {
					wpbruecke_review_form_open( 'legal_confirm', $post->ID );
					submit_button( __( 'My legal text is in', 'wpbruecke-connector' ), 'primary', 'submit', false );
					echo '</form>';
				}
				echo '</div>';
			} elseif ( in_array( $post->post_status, wpbruecke_preview_statuses(), true ) ) {
				if ( wpbruecke_review_can_publish( $post ) ) {
					echo '<div style="margin-top:16px">';
					wpbruecke_review_form_open( 'publish', $post->ID );
					submit_button( __( 'Publish now', 'wpbruecke-connector' ), 'primary', 'submit', false );
					echo '</form>';
					wpbruecke_review_form_open( 'schedule', $post->ID );
					echo '<input type="datetime-local" name="wpb_when" required /> ';
					submit_button( __( 'Schedule', 'wpbruecke-connector' ), 'secondary', 'submit', false );
					echo '</form></div>';
					echo '<p class="description">' . esc_html( sprintf( 'Schedule uses the site timezone (%s).', wp_timezone_string() ) ) . '</p>';
				} else {
					echo '<p>' . esc_html__( 'Your user cannot publish, so Publish and Schedule are not offered.', 'wpbruecke-connector' ) . '</p>';
				}
			}
		}
	} elseif ( ! $post_id ) {
		echo '<p>' . esc_html__( 'Open this screen from the WPBrücke review desk or from the Review link in the post list.', 'wpbruecke-connector' ) . '</p>';
	}
	wpbruecke_review_legal_skeletons_section( $post ? (int) $post->ID : 0 );
	wpbruecke_review_changeset_section();
	echo '</div>';
}

/**
 * Common start of every POST handler: nonce, then the post.
 *
 * @param string $verb Verb.
 * @param array  $stored The meta rows the click was checked against (by ref): write these, a second read may differ.
 * @return WP_Post
 */
function wpbruecke_review_begin( $verb, &$stored = null ) {
	$post_id = isset( $_POST['post'] ) ? absint( wp_unslash( $_POST['post'] ) ) : 0; // phpcs:ignore WordPress.Security.NonceVerification.Missing -- checked on the next line.
	check_admin_referer( wpbruecke_review_nonce_action( $verb, $post_id ) );
	$post = $post_id ? get_post( $post_id ) : null;
	if ( ! $post || ! current_user_can( 'edit_post', $post->ID ) ) {
		wpbruecke_review_redirect( $post_id, 'denied' );
	}
	$seen = isset( $_POST['seen'] ) ? sanitize_key( wp_unslash( $_POST['seen'] ) ) : '';
	$stored = wpbruecke_stored_meta( $post->ID );
	if ( ! hash_equals( wpbruecke_review_seen( $post, $stored ), $seen ) ) {
		wpbruecke_review_redirect( $post_id, 'post_changed' );
	}
	return $post;
}

/**
 * POST publish: the person's own publish right.
 */
function wpbruecke_review_publish() {
	$post = wpbruecke_review_begin( 'publish' );
	if ( ! wpbruecke_review_can_publish( $post ) ) {
		wpbruecke_review_redirect( $post->ID, 'denied' );
	}
	if ( ! in_array( $post->post_status, wpbruecke_preview_statuses(), true ) ) {
		wpbruecke_review_redirect( $post->ID, 'not_draft' );
	}
	if ( (int) get_post_meta( $post->ID, '_wpbruecke_source', true ) > 0 ) {
		wpbruecke_review_redirect( $post->ID, 'denied' );
	}
	if ( function_exists( 'wpbruecke_is_legal_skeleton' ) && wpbruecke_is_legal_skeleton( $post->ID ) ) {
		wpbruecke_review_redirect( $post->ID, 'legal_skeleton' );
	}
	$result = wp_update_post(
		array(
			'ID'            => $post->ID,
			'post_status'   => 'publish',
			'post_date'     => current_time( 'mysql' ),
			'post_date_gmt' => current_time( 'mysql', true ),
			'edit_date'     => true,
		),
		true
	);
	wpbruecke_review_redirect( $post->ID, is_wp_error( $result ) || ! $result ? 'failed' : 'published' );
}
add_action( 'admin_post_wpbruecke_review_publish', 'wpbruecke_review_publish' );

/**
 * POST schedule: a future date in the site's time zone, the person's own publish right.
 */
function wpbruecke_review_schedule() {
	$post = wpbruecke_review_begin( 'schedule' );
	if ( ! wpbruecke_review_can_publish( $post ) ) {
		wpbruecke_review_redirect( $post->ID, 'denied' );
	}
	if ( ! in_array( $post->post_status, wpbruecke_preview_statuses(), true ) ) {
		wpbruecke_review_redirect( $post->ID, 'not_draft' );
	}
	if ( (int) get_post_meta( $post->ID, '_wpbruecke_source', true ) > 0 ) {
		wpbruecke_review_redirect( $post->ID, 'denied' );
	}
	if ( function_exists( 'wpbruecke_is_legal_skeleton' ) && wpbruecke_is_legal_skeleton( $post->ID ) ) {
		wpbruecke_review_redirect( $post->ID, 'legal_skeleton' );
	}
	$raw  = isset( $_POST['wpb_when'] ) ? sanitize_text_field( wp_unslash( $_POST['wpb_when'] ) ) : ''; // phpcs:ignore WordPress.Security.NonceVerification.Missing -- checked in wpbruecke_review_begin().
	$when = DateTimeImmutable::createFromFormat( 'Y-m-d\TH:i', $raw, wp_timezone() );
	if ( ! $when || $when->getTimestamp() <= time() + 60 ) {
		wpbruecke_review_redirect( $post->ID, 'bad_date' );
	}
	$local  = $when->format( 'Y-m-d H:i:s' );
	$result = wp_update_post(
		array(
			'ID'            => $post->ID,
			'post_status'   => 'future',
			'post_date'     => $local,
			'post_date_gmt' => get_gmt_from_date( $local ),
			'edit_date'     => true,
		),
		true
	);
	wpbruecke_review_redirect( $post->ID, is_wp_error( $result ) || ! $result ? 'failed' : 'scheduled' );
}
add_action( 'admin_post_wpbruecke_review_schedule', 'wpbruecke_review_schedule' );

/**
 * Whether a copy was staged through the Elementor route.
 *
 * @param WP_Post $copy Copy.
 * @return bool
 */
function wpbruecke_review_is_elementor_copy( $copy ) {
	return function_exists( 'wpbruecke_elementor_apply_copy' ) && (bool) get_post_meta( $copy->ID, WPBRUECKE_ELEMENTOR_BASE_META, true );
}

/**
 * Copy all GeneratePress `_generate-*` post meta from a staged copy onto the live post (M-G2 / R19).
 *
 * @param array $stored    Meta rows of the staged copy.
 * @param int   $source_id Live post ID.
 */
function wpbruecke_review_copy_generate_meta( $stored, $source_id ) {
	foreach ( $stored as $meta_key => $values ) {
		if ( 0 !== strpos( (string) $meta_key, '_generate-' ) ) {
			continue;
		}
		$val = maybe_unserialize( $values[0] );
		if ( '' === $val ) {
			delete_post_meta( (int) $source_id, $meta_key );
		} else {
			update_post_meta( (int) $source_id, $meta_key, wp_slash( $val ) );
		}
	}
}

/**
 * POST apply: copy a draft copy onto its live post with the person's own rights, then trash the copy.
 */
function wpbruecke_review_apply() {
	$copy      = wpbruecke_review_begin( 'apply', $stored );
	$source_id = (int) get_post_meta( $copy->ID, '_wpbruecke_source', true );
	$source    = $source_id && $source_id !== $copy->ID ? get_post( $source_id ) : null;
	if ( ! $source || 'trash' === $source->post_status || $source->post_type !== $copy->post_type ) {
		wpbruecke_review_redirect( $copy->ID, 'no_source' );
	}
	if ( ! current_user_can( 'edit_post', $source->ID ) || ! current_user_can( 'delete_post', $copy->ID ) ) {
		wpbruecke_review_redirect( $copy->ID, 'denied' );
	}
	if ( wpbruecke_review_is_elementor_copy( $copy ) ) {
		$result = wpbruecke_elementor_apply_copy( $copy );
		if ( is_wp_error( $result ) ) {
			$codes = array(
				'rest_forbidden'   => 'denied',
				'live_changed'     => 'live_changed',
				'kses_would_strip' => 'kses_stripped',
			);
			$code  = $result->get_error_code();
			wpbruecke_review_redirect( $copy->ID, isset( $codes[ $code ] ) ? $codes[ $code ] : 'failed' );
		}
		wpbruecke_review_redirect( $source->ID, 'applied' );
	}
	if ( wpbruecke_review_live_changed( $copy, $source ) ) {
		wpbruecke_review_redirect( $copy->ID, 'live_changed' );
	}
	$result = wp_update_post(
		wp_slash(
			array(
				'ID'           => $source->ID,
				'post_title'   => $copy->post_title,
				'post_content' => $copy->post_content,
				'post_excerpt' => $copy->post_excerpt,
			)
		),
		true
	);
	if ( is_wp_error( $result ) || ! $result ) {
		wpbruecke_review_redirect( $copy->ID, 'failed' );
	}
	$thumbnail = isset( $stored['_thumbnail_id'][0] ) ? (int) $stored['_thumbnail_id'][0] : 0;
	if ( $thumbnail ) {
		set_post_thumbnail( $source->ID, $thumbnail );
	} else {
		delete_post_thumbnail( $source->ID );
	}
	foreach ( wpbruecke_seo_copy_keys() as $key ) {
		if ( isset( $stored[ $key ][0] ) ) {
			update_post_meta( $source->ID, $key, wp_slash( maybe_unserialize( $stored[ $key ][0] ) ) );
		}
	}
	wpbruecke_review_copy_generate_meta( $stored, $source->ID );
	update_post_meta( $copy->ID, '_wpbruecke_applied', time() );
	wp_trash_post( $copy->ID );
	wpbruecke_review_redirect( $source->ID, 'applied' );
}
add_action( 'admin_post_wpbruecke_review_apply', 'wpbruecke_review_apply' );

/**
 * POST wpbruecke_changeset_apply: apply all or selected staged lines with per-line capability checks.
 */
function wpbruecke_review_changeset_apply() {
	check_admin_referer( wpbruecke_changeset_nonce_action( 'apply' ) );
	if ( ! current_user_can( 'edit_posts' ) ) {
		wpbruecke_review_redirect( 0, 'denied' );
	}
	// phpcs:disable WordPress.Security.NonceVerification.Missing -- verified above via check_admin_referer.
	$mode     = isset( $_POST['mode'] ) ? sanitize_key( wp_unslash( $_POST['mode'] ) ) : 'all';
	$selected = null;
	if ( 'selected' === $mode ) {
		$raw_ops  = isset( $_POST['ops'] ) && is_array( $_POST['ops'] ) ? array_map( 'sanitize_text_field', wp_unslash( $_POST['ops'] ) ) : array();
		$selected = array_values( array_filter( $raw_ops ) );
	}
	$seen_hash = isset( $_POST['set_hash'] ) ? sanitize_key( wp_unslash( $_POST['set_hash'] ) ) : '';
	// phpcs:enable
	$res = wpbruecke_changeset_apply( $selected, $seen_hash );
	if ( is_wp_error( $res ) ) {
		$err_code = $res->get_error_code();
		if ( 'wpbruecke_set_changed' === $err_code || 'wpbruecke_busy' === $err_code ) {
			wpbruecke_review_redirect( 0, 'wpbruecke_busy' === $err_code ? 'cs_busy' : 'cs_changed' );
		}
		wpbruecke_review_set_detail( $res->get_error_message() );
		$map = array(
			'wpbruecke_denied'             => 'denied',
			'wpbruecke_nothing_staged'     => 'cs_nothing',
			'wpbruecke_nothing_selected'   => 'cs_nothing',
			'wpbruecke_missing_dependency' => 'cs_dep_missing',
		);
		wpbruecke_review_redirect( 0, isset( $map[ $err_code ] ) ? $map[ $err_code ] : 'failed' );
	}
	$has_skips = ! empty( $res['skipped_denied'] ) || ! empty( $res['skipped_conflict'] ) || ! empty( $res['failed'] );
	if ( $has_skips ) {
		wpbruecke_review_set_detail(
			sprintf(
				'Applied: %d, conflicts: %d, denied: %d, failed: %d.',
				count( $res['applied'] ),
				count( $res['skipped_conflict'] ),
				count( $res['skipped_denied'] ),
				count( $res['failed'] )
			)
		);
		wpbruecke_review_redirect( 0, 'cs_partial' );
	}
	wpbruecke_review_redirect( 0, 'cs_applied' );
}
add_action( 'admin_post_wpbruecke_changeset_apply', 'wpbruecke_review_changeset_apply' );

/**
 * POST wpbruecke_changeset_undo: undo the last applied snapshot with per-line capability & after_hash checks.
 */
function wpbruecke_review_changeset_undo() {
	check_admin_referer( wpbruecke_changeset_nonce_action( 'undo' ) );
	if ( ! current_user_can( 'edit_posts' ) ) {
		wpbruecke_review_redirect( 0, 'denied' );
	}
	$seen_hash = isset( $_POST['undo_hash'] ) ? sanitize_key( wp_unslash( $_POST['undo_hash'] ) ) : ''; // phpcs:ignore WordPress.Security.NonceVerification.Missing -- verified above.
	$res       = wpbruecke_changeset_undo( $seen_hash );
	if ( is_wp_error( $res ) ) {
		$err_code = $res->get_error_code();
		if ( 'wpbruecke_busy' === $err_code || 'wpbruecke_undo_changed' === $err_code ) {
			wpbruecke_review_redirect( 0, 'wpbruecke_busy' === $err_code ? 'cs_busy' : 'cs_undo_changed' );
		}
		wpbruecke_review_set_detail( $res->get_error_message() );
		$code = 'wpbruecke_denied' === $err_code ? 'denied' : ( 'wpbruecke_nothing_to_undo' === $err_code ? 'cs_no_undo' : 'failed' );
		wpbruecke_review_redirect( 0, $code );
	}
	$left = array_merge( $res['skipped_edited'], $res['failed'] );
	if ( $left ) {
		$names = array();
		foreach ( $left as $line ) {
			$names[] = $line['words'] . ' (' . $line['reason'] . ')';
		}
		wpbruecke_review_set_detail( implode( '; ', $names ) );
		wpbruecke_review_redirect( 0, $res['undone'] ? 'cs_undone_part' : 'cs_undone_none' );
	}
	wpbruecke_review_redirect( 0, 'cs_undone' );
}
add_action( 'admin_post_wpbruecke_changeset_undo', 'wpbruecke_review_changeset_undo' );

/**
 * POST wpbruecke_changeset_discard: discard all staged ops.
 */
function wpbruecke_review_changeset_discard() {
	check_admin_referer( wpbruecke_changeset_nonce_action( 'discard' ) );
	if ( ! current_user_can( 'edit_posts' ) ) {
		wpbruecke_review_redirect( 0, 'denied' );
	}
	$seen_hash = isset( $_POST['set_hash'] ) ? sanitize_key( wp_unslash( $_POST['set_hash'] ) ) : ''; // phpcs:ignore WordPress.Security.NonceVerification.Missing -- verified above.
	$res       = wpbruecke_changeset_discard( null, $seen_hash );
	if ( is_wp_error( $res ) ) {
		wpbruecke_review_redirect( 0, 'wpbruecke_busy' === $res->get_error_code() ? 'cs_busy' : 'cs_changed' );
	}
	wpbruecke_review_redirect( 0, 'cs_discarded' );
}
add_action( 'admin_post_wpbruecke_changeset_discard', 'wpbruecke_review_changeset_discard' );

/**
 * Render the blocking go-live warning listing any pending legal skeleton drafts (L2, R44).
 *
 * @param int $skip_post_id Post ID already showing the inline skeleton banner above.
 */
function wpbruecke_review_legal_skeletons_section( $skip_post_id = 0 ) {
	if ( ! function_exists( 'wpbruecke_legal_list_skeletons' ) ) {
		return;
	}
	$items = array();
	foreach ( wpbruecke_legal_list_skeletons() as $row ) {
		if ( (int) $row['id'] !== (int) $skip_post_id ) {
			$items[] = $row;
		}
	}
	if ( empty( $items ) ) {
		return;
	}
	echo '<div class="notice notice-error wpbruecke-legal-skeleton-warning" style="max-width:1040px;margin:16px 0;">';
	echo '<p><strong>' . esc_html__( 'Blocking go-live warning: legal skeleton pages still need your legal text.', 'wpbruecke-connector' ) . '</strong></p>';
	echo '<ul>';
	foreach ( $items as $row ) {
		$pid   = (int) $row['id'];
		$title = '' !== (string) $row['title'] ? (string) $row['title'] : '#' . $pid;
		echo '<li style="margin-bottom:8px;"><a href="' . esc_url( wpbruecke_review_url( $pid ) ) . '">' . esc_html( $title ) . '</a> (' . esc_html( (string) $row['status'] ) . ') ';
		$can_confirm = ( 'page' === $row['type'] ) ? current_user_can( 'edit_page', $pid ) : current_user_can( 'edit_post', $pid );
		if ( $can_confirm ) {
			wpbruecke_review_form_open( 'legal_confirm', $pid );
			submit_button( __( 'My legal text is in', 'wpbruecke-connector' ), 'secondary', 'submit', false );
			echo '</form>';
		}
		echo '</li>';
	}
	echo '</ul></div>';
}

/**
 * POST legal_confirm ("My legal text is in"): removes _wpbruecke_legal_skeleton after nonce & edit_page check.
 */
function wpbruecke_review_legal_confirm() {
	$post = wpbruecke_review_begin( 'legal_confirm' );
	if ( 'page' === $post->post_type && ! current_user_can( 'edit_page', $post->ID ) ) {
		wpbruecke_review_redirect( $post->ID, 'denied' );
	}
	if ( function_exists( 'wpbruecke_legal_clear_skeleton' ) ) {
		wpbruecke_legal_clear_skeleton( $post->ID );
	} else {
		delete_post_meta( $post->ID, '_wpbruecke_legal_skeleton' );
	}
	wpbruecke_review_redirect( $post->ID, 'legal_confirmed' );
}
add_action( 'admin_post_wpbruecke_review_legal_confirm', 'wpbruecke_review_legal_confirm' );
