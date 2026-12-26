<?php
/**
 * Change-set store, PHP kind table, dependency ordering, Apply, Undo, Discard and write log.
 *
 * The connector is the sole authority on what a change-set line is (R3): clients send only
 * kind, key, value and optional depends_on. PHP validates against the hardcoded kind table,
 * computes required capabilities (`needs`), reads & hashes live baselines (`base`), and renders
 * plain-word descriptions (`words`, `before_after`) solely from the stored sanitized payload.
 *
 * Apply, Undo and Discard run only from admin-post.php with a nonce and the clicking person's
 * own per-line capabilities (`needs`).
 *
 * @package WPBrueckeConnector
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

define( 'WPBRUECKE_CHANGESET_OPTION', 'wpbruecke_changeset' );
define( 'WPBRUECKE_CHANGESET_LOG_OPTION', 'wpbruecke_changeset_log' );
define( 'WPBRUECKE_CHANGESET_MAX_OPS', 200 );
define( 'WPBRUECKE_CHANGESET_MAX_SNAPSHOTS', 20 );
define( 'WPBRUECKE_CHANGESET_MAX_LOG', 200 );

/**
 * Internal kind registry storage.
 *
 * @param string|null $action Optional control action: 'get', 'set', 'reset', 'init'.
 * @param string      $kind   Kind slug for 'set'.
 * @param array       $spec   Kind spec array for 'set'.
 * @return array
 */
function wpbruecke_changeset_kind_store( $action = 'get', $kind = '', $spec = array() ) {
	static $kinds       = array();
	static $initialized = false;

	if ( 'reset' === $action ) {
		$kinds       = array();
		$initialized = false;
		return $kinds;
	}

	if ( 'set' === $action ) {
		$kinds[ $kind ] = $spec;
		return $kinds;
	}

	if ( 'init' === $action && ! $initialized ) {
		$initialized = true;
		if ( function_exists( 'do_action' ) ) {
			/**
			 * Fires once when change-set kinds are first queried so tracks can register kinds.
			 */
			do_action( 'wpbruecke_register_changeset_kinds' );
		}
	}

	return $kinds;
}

/**
 * Register one change-set kind in the connector's PHP kind table.
 *
 * Required keys in $spec:
 * - needs     (string[]) Non-empty list of WordPress capabilities required for Apply and Undo.
 * - validate  (callable) ( $key, $value ) -> true|array|WP_Error.
 * - read_live (callable) ( $key ) -> mixed.
 * - describe  (callable) ( $op ) -> array( 'words' => string, 'before_after' => array() ).
 * - apply     (callable) ( $op ) -> array|WP_Error.
 *
 * Optional keys in $spec:
 * - label            (string)   Human-readable kind label.
 * - undo             (string)   'lossless' (default), 'by_id', or 'not_lossless'.
 * - undo_mode        (callable) ( $key, $value ) -> 'lossless'|'by_id'|'not_lossless'.
 * - undo_op          (callable) ( $op, $snapshot_line ) -> array|WP_Error.
 * - depends_on_kinds (string[]) Implicit dependency kind slugs.
 * - available        (callable) () -> true|WP_Error (checks whether a required plugin/theme is active).
 * - warning          (callable) ( $op ) -> string|null (optional review-screen warning).
 * - secret_keys      (string[]) Fields (or keys of this kind) whose values no answer and no screen may show.
 * - public_value     (callable) ( $value ) -> mixed: the live value without what is secret in it.
 *
 * @param string $kind Kind slug (lowercase letters, digits, underscores).
 * @param array  $spec Kind definition.
 * @return true|WP_Error
 */
function wpbruecke_changeset_register_kind( $kind, $spec ) {
	if ( ! is_string( $kind ) || ! preg_match( '/^[a-z][a-z0-9_]{0,49}$/', $kind ) ) {
		return new WP_Error( 'wpbruecke_invalid_kind', 'Change-set kind must be a lowercase slug.' );
	}
	if ( ! is_array( $spec ) ) {
		return new WP_Error( 'wpbruecke_invalid_kind', 'Change-set kind spec must be an array.' );
	}
	$needs = isset( $spec['needs'] ) && is_array( $spec['needs'] ) ? array_values( array_filter( $spec['needs'], 'is_string' ) ) : array();
	if ( empty( $needs ) ) {
		return new WP_Error( 'wpbruecke_invalid_kind', 'Change-set kind must declare non-empty needs capabilities.' );
	}
	foreach ( array( 'validate', 'read_live', 'describe', 'apply' ) as $cb ) {
		if ( empty( $spec[ $cb ] ) || ! is_callable( $spec[ $cb ] ) ) {
			return new WP_Error( 'wpbruecke_invalid_kind', sprintf( 'Change-set kind %s requires callable %s.', $kind, $cb ) );
		}
	}
	$undo_mode = isset( $spec['undo'] ) ? (string) $spec['undo'] : 'lossless';
	if ( ! in_array( $undo_mode, array( 'lossless', 'by_id', 'not_lossless' ), true ) ) {
		return new WP_Error( 'wpbruecke_invalid_kind', 'Change-set kind undo must be lossless, by_id, or not_lossless.' );
	}
	$depends = isset( $spec['depends_on_kinds'] ) && is_array( $spec['depends_on_kinds'] )
		? array_values( array_filter( $spec['depends_on_kinds'], 'is_string' ) )
		: array();
	$secrets = isset( $spec['secret_keys'] ) && is_array( $spec['secret_keys'] )
		? array_values( array_filter( $spec['secret_keys'], 'is_string' ) )
		: array();

	$normalized = array(
		'kind'             => $kind,
		'label'            => isset( $spec['label'] ) && is_string( $spec['label'] ) ? $spec['label'] : $kind,
		'needs'            => $needs,
		'undo'             => $undo_mode,
		'undo_mode'        => ( isset( $spec['undo_mode'] ) && is_callable( $spec['undo_mode'] ) ) ? $spec['undo_mode'] : null,
		'depends_on_kinds' => $depends,
		'validate'         => $spec['validate'],
		'read_live'        => $spec['read_live'],
		'describe'         => $spec['describe'],
		'apply'            => $spec['apply'],
		'undo_op'          => ( isset( $spec['undo_op'] ) && is_callable( $spec['undo_op'] ) ) ? $spec['undo_op'] : null,
		'available'        => ( isset( $spec['available'] ) && is_callable( $spec['available'] ) ) ? $spec['available'] : null,
		'warning'          => ( isset( $spec['warning'] ) && is_callable( $spec['warning'] ) ) ? $spec['warning'] : null,
		'secret_keys'      => $secrets,
		'public_value'     => ( isset( $spec['public_value'] ) && is_callable( $spec['public_value'] ) ) ? $spec['public_value'] : null,
	);
	wpbruecke_changeset_kind_store( 'set', $kind, $normalized );
	return true;
}

/**
 * All registered change-set kinds, sorted by kind slug.
 *
 * @return array<string, array>
 */
function wpbruecke_changeset_kinds() {
	wpbruecke_changeset_kind_store( 'init' );
	$kinds = wpbruecke_changeset_kind_store( 'get' );
	ksort( $kinds );
	return $kinds;
}

/**
 * One registered change-set kind spec, or null if not registered.
 *
 * @param string $kind Kind slug.
 * @return array|null
 */
function wpbruecke_changeset_get_kind( $kind ) {
	$kinds = wpbruecke_changeset_kinds();
	return isset( $kinds[ $kind ] ) ? $kinds[ $kind ] : null;
}

/**
 * Whether a change-set kind is registered.
 *
 * @param string $kind Kind slug.
 * @return bool
 */
function wpbruecke_changeset_has_kind( $kind ) {
	return null !== wpbruecke_changeset_get_kind( $kind );
}

/**
 * Sorted list of registered change-set kind slugs.
 *
 * @return string[]
 */
function wpbruecke_changeset_kind_names() {
	return array_keys( wpbruecke_changeset_kinds() );
}

/**
 * Normalize any PHP value for deterministic JSON hashing (associative keys sorted recursively).
 *
 * @param mixed $value Value.
 * @return mixed
 */
function wpbruecke_changeset_canonical( $value ) {
	if ( is_object( $value ) ) {
		$value = get_object_vars( $value );
	}
	if ( ! is_array( $value ) ) {
		return $value;
	}
	$is_list = array_keys( $value ) === range( 0, count( $value ) - 1 );
	if ( ! $is_list ) {
		ksort( $value );
	}
	foreach ( $value as $k => $v ) {
		$value[ $k ] = wpbruecke_changeset_canonical( $v );
	}
	return $value;
}

/**
 * Deterministic SHA-256 hash of any live or staged value.
 *
 * @param mixed $value Value.
 * @return string 64-char hex hash.
 */
function wpbruecke_changeset_hash( $value ) {
	$json = wp_json_encode( wpbruecke_changeset_canonical( $value ) );
	return hash( 'sha256', is_string( $json ) ? $json : '' );
}

/**
 * Generate a unique op id.
 *
 * @return string
 */
function wpbruecke_changeset_new_op_id() {
	try {
		return 'op_' . bin2hex( random_bytes( 6 ) );
	} catch ( Exception $e ) {
		return 'op_' . substr( md5( uniqid( '', true ) ), 0, 12 );
	}
}

/**
 * Load the change-set store from options (migrating any legacy 0.5.0 staged brand first).
 *
 * @param bool $migrate Whether to trigger legacy brand migration.
 * @return array{run:string|null,ops:array,snapshots:array}
 */
function wpbruecke_changeset_load( $migrate = true ) {
	if ( $migrate && function_exists( 'wpbruecke_migrate_staged_brand' ) ) {
		wpbruecke_migrate_staged_brand();
	}
	$raw = get_option( WPBRUECKE_CHANGESET_OPTION );
	if ( ! is_array( $raw ) ) {
		return array(
			'run'       => null,
			'ops'       => array(),
			'snapshots' => array(),
		);
	}
	return array(
		'run'       => isset( $raw['run'] ) && is_string( $raw['run'] ) ? $raw['run'] : null,
		'ops'       => isset( $raw['ops'] ) && is_array( $raw['ops'] ) ? array_values( $raw['ops'] ) : array(),
		'snapshots' => isset( $raw['snapshots'] ) && is_array( $raw['snapshots'] ) ? array_values( $raw['snapshots'] ) : array(),
	);
}

/**
 * Lets one request at a time change the store: each loads it, works on its copy and saves the whole.
 * Held while the returned object lives, so a caller keeps it in a local variable. A request that already
 * holds the lock gets it again.
 */
class WPBruecke_Changeset_Lock {
	const OPTION = 'wpbruecke_changeset_lock';
	const WAIT   = 5;   // Seconds to wait for another request.
	const STALE  = 120; // Seconds without a save after which a lock belongs to a killed request.

	/**
	 * This request's lock row, or empty.
	 *
	 * @var string
	 */
	private static $held = '';

	/**
	 * Take the lock.
	 *
	 * @return self|WP_Error
	 */
	public static function take() {
		global $wpdb;
		if ( '' !== self::$held ) {
			return new self( false );
		}
		// phpcs:disable WordPress.DB.DirectDatabaseQuery -- a lock must not pass through the options cache.
		for ( $until = microtime( true ) + self::WAIT; ; usleep( 200000 ) ) {
			$mine = time() . ' ' . uniqid( '', true );
			$got  = $wpdb->query( $wpdb->prepare( "INSERT IGNORE INTO {$wpdb->options} (option_name, option_value, autoload) VALUES (%s, %s, 'off')", self::OPTION, $mine ) );
			if ( ! $got ) {
				$theirs = (string) $wpdb->get_var( $wpdb->prepare( "SELECT option_value FROM {$wpdb->options} WHERE option_name = %s", self::OPTION ) );
				if ( '' !== $theirs && (int) $theirs < time() - self::STALE ) {
					$got = $wpdb->update( $wpdb->options, array( 'option_value' => $mine ), array( 'option_name' => self::OPTION, 'option_value' => $theirs ) );
				}
			}
			if ( $got ) {
				self::$held = $mine;
				break;
			}
			if ( microtime( true ) >= $until ) {
				return new WP_Error( 'wpbruecke_busy', __( 'Another change to the staged lines is still running, so nothing was done. Try again in a few seconds.', 'wpbruecke-connector' ), array( 'status' => 409 ) );
			}
		}
		// phpcs:enable
		// What this request read before it had the lock may be old.
		wp_cache_delete( WPBRUECKE_CHANGESET_OPTION, 'options' );
		wp_cache_delete( WPBRUECKE_CHANGESET_LOG_OPTION, 'options' );
		wp_cache_delete( 'notoptions', 'options' );
		register_shutdown_function( array( __CLASS__, 'release' ) );
		return new self( true );
	}

	/**
	 * Whether this object gives the lock back.
	 *
	 * @var bool
	 */
	private $owner;

	/**
	 * Use take().
	 *
	 * @param bool $owner Whether this object gives the lock back.
	 */
	private function __construct( $owner ) {
		$this->owner = $owner;
	}

	/** Give the lock back when the function that took it ends. */
	public function __destruct() {
		if ( $this->owner ) {
			self::release();
		}
	}

	/** Show other requests that this one is still at work. */
	public static function refresh() {
		global $wpdb;
		$next = time() . strstr( self::$held, ' ' );
		if ( '' !== self::$held && $next !== self::$held ) {
			$wpdb->update( $wpdb->options, array( 'option_value' => $next ), array( 'option_name' => self::OPTION, 'option_value' => self::$held ) ); // phpcs:ignore WordPress.DB.DirectDatabaseQuery
			self::$held = $next;
		}
	}

	/** Remove this request's lock row; also runs when PHP stops at a fatal error or its time limit. */
	public static function release() {
		global $wpdb;
		if ( '' !== self::$held ) {
			$wpdb->delete( $wpdb->options, array( 'option_name' => self::OPTION, 'option_value' => self::$held ) ); // phpcs:ignore WordPress.DB.DirectDatabaseQuery
			self::$held = '';
		}
	}
}

/**
 * Whether a line still waits for the person (staged, in conflict or failed).
 *
 * @param array $op Op.
 * @return bool
 */
function wpbruecke_changeset_is_open( $op ) {
	return in_array( $op['state'], array( 'staged', 'conflict', 'failed' ), true );
}

/**
 * Save the change-set store (autoload off).
 *
 * @param array $store Store.
 * @return bool
 */
function wpbruecke_changeset_save( $store ) {
	WPBruecke_Changeset_Lock::refresh();
	if ( count( $store['snapshots'] ) > WPBRUECKE_CHANGESET_MAX_SNAPSHOTS ) {
		$store['snapshots'] = array_slice( $store['snapshots'], -WPBRUECKE_CHANGESET_MAX_SNAPSHOTS );
	}
	// Finished lines are history: over the limit the oldest go, except those an Undo still needs.
	$extra = count( $store['ops'] ) - WPBRUECKE_CHANGESET_MAX_OPS;
	if ( $extra > 0 ) {
		$undoable = array();
		foreach ( $store['snapshots'] as $snapshot ) {
			$undoable += array_flip( (array) $snapshot['ops'] );
		}
		foreach ( $store['ops'] as $i => $op ) {
			if ( $extra > 0 && ! wpbruecke_changeset_is_open( $op ) && ! isset( $undoable[ $op['id'] ] ) ) {
				unset( $store['ops'][ $i ] );
				$extra--;
			}
		}
		$store['ops'] = array_values( $store['ops'] );
	}
	$existing = get_option( WPBRUECKE_CHANGESET_OPTION, null );
	if ( null === $existing || false === $existing ) {
		return add_option( WPBRUECKE_CHANGESET_OPTION, $store, '', false );
	}
	return update_option( WPBRUECKE_CHANGESET_OPTION, $store, false );
}

/**
 * Append one line to the connector's change-set write log (ring buffer, autoload off).
 *
 * @param string      $action Action (stage, remove, clear, apply, undo, discard).
 * @param string      $op_id  Op id or empty.
 * @param string      $kind   Kind slug or empty.
 * @param string      $key    Key or empty.
 * @param string      $result ok|conflict|denied|failed|skipped.
 * @param string|null $error  Optional message.
 */
function wpbruecke_changeset_log( $action, $op_id = '', $kind = '', $key = '', $result = 'ok', $error = null ) {
	$log = get_option( WPBRUECKE_CHANGESET_LOG_OPTION, array() );
	if ( ! is_array( $log ) ) {
		$log = array();
	}
	$entry = array(
		'at'     => gmdate( 'c' ),
		'by'     => function_exists( 'get_current_user_id' ) ? (int) get_current_user_id() : 0,
		'action' => (string) $action,
		'op_id'  => (string) $op_id,
		'kind'   => (string) $kind,
		'key'    => (string) $key,
		'result' => (string) $result,
		'error'  => is_string( $error ) && '' !== $error ? substr( $error, 0, 240 ) : null,
	);
	$log[] = $entry;
	if ( count( $log ) > WPBRUECKE_CHANGESET_MAX_LOG ) {
		$log = array_slice( $log, -WPBRUECKE_CHANGESET_MAX_LOG );
	}
	$existing = get_option( WPBRUECKE_CHANGESET_LOG_OPTION, null );
	if ( null === $existing || false === $existing ) {
		add_option( WPBRUECKE_CHANGESET_LOG_OPTION, $log, '', false );
	} else {
		update_option( WPBRUECKE_CHANGESET_LOG_OPTION, $log, false );
	}
	if ( function_exists( 'do_action' ) ) {
		do_action( 'wpbruecke_changeset_logged', $entry );
	}
}

/**
 * Implicit kind-level dependency map (RS51, PLAN §5): kind => kinds that must run before it.
 *
 * @return array<string, string[]>
 */
function wpbruecke_changeset_implicit_kind_deps() {
	return array(
		'gp_element'         => array( 'gp_module' ),
		'gp_font'            => array( 'gp_module' ),
		'gp_setting'         => array( 'gp_module' ),
		'gp_settings'        => array( 'gp_module' ),
		'gp_module_setting'  => array( 'gp_module' ),
		'gp_module_settings' => array( 'gp_module' ),
		'gp_typography'      => array( 'gp_font', 'gp_module' ),
		'gb_style'           => array( 'gb_tokens' ),
	);
}

/**
 * Effective dependency op ids for one op among a map of ops by id.
 *
 * Combines explicit `depends_on` and implicit kind-level dependencies among staged ops.
 *
 * @param array              $op     Target op.
 * @param array<string,array> $by_id All candidate ops keyed by id.
 * @return string[]
 */
function wpbruecke_changeset_effective_deps( $op, $by_id ) {
	$deps = array();
	if ( ! empty( $op['depends_on'] ) && is_array( $op['depends_on'] ) ) {
		foreach ( $op['depends_on'] as $dep_id ) {
			if ( is_string( $dep_id ) && '' !== $dep_id && $dep_id !== $op['id'] ) {
				$deps[ $dep_id ] = true;
			}
		}
	}
	$spec          = wpbruecke_changeset_get_kind( $op['kind'] );
	$implicit_map  = wpbruecke_changeset_implicit_kind_deps();
	$needed_kinds  = isset( $implicit_map[ $op['kind'] ] ) ? $implicit_map[ $op['kind'] ] : array();
	if ( $spec && ! empty( $spec['depends_on_kinds'] ) ) {
		$needed_kinds = array_unique( array_merge( $needed_kinds, $spec['depends_on_kinds'] ) );
	}
	if ( ! empty( $needed_kinds ) ) {
		foreach ( $by_id as $other_id => $other ) {
			if ( $other_id === $op['id'] ) {
				continue;
			}
			if ( in_array( $other['kind'], $needed_kinds, true ) && 'staged' === $other['state'] ) {
				$deps[ $other_id ] = true;
			}
		}
	}
	return array_keys( $deps );
}

/**
 * Topologically sort ops by explicit depends_on and implicit kind order.
 *
 * @param array[] $ops List of op arrays.
 * @return array[]|WP_Error Sorted list of ops or cycle error.
 */
function wpbruecke_changeset_sort_ops( $ops ) {
	$by_id = array();
	$order = array();
	foreach ( $ops as $i => $op ) {
		$by_id[ $op['id'] ] = $op;
		$order[ $op['id'] ] = $i;
	}
	$in_degree = array();
	$edges     = array();
	foreach ( $by_id as $id => $op ) {
		$in_degree[ $id ] = 0;
		$edges[ $id ]     = array();
	}
	foreach ( $by_id as $id => $op ) {
		foreach ( wpbruecke_changeset_effective_deps( $op, $by_id ) as $dep_id ) {
			if ( isset( $by_id[ $dep_id ] ) ) {
				$edges[ $dep_id ][] = $id;
				$in_degree[ $id ]++;
			}
		}
	}
	$ready = array();
	foreach ( $in_degree as $id => $deg ) {
		if ( 0 === $deg ) {
			$ready[] = $id;
		}
	}
	usort(
		$ready,
		function ( $a, $b ) use ( $order ) {
			return $order[ $a ] - $order[ $b ];
		}
	);
	$sorted = array();
	while ( ! empty( $ready ) ) {
		$id       = array_shift( $ready );
		$sorted[] = $by_id[ $id ];
		foreach ( $edges[ $id ] as $next ) {
			$in_degree[ $next ]--;
			if ( 0 === $in_degree[ $next ] ) {
				$ready[] = $next;
				usort(
					$ready,
					function ( $a, $b ) use ( $order ) {
						return $order[ $a ] - $order[ $b ];
					}
				);
			}
		}
	}
	if ( count( $sorted ) !== count( $by_id ) ) {
		return new WP_Error( 'wpbruecke_dependency_cycle', __( 'Change-set operations have a dependency cycle.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
	}
	return $sorted;
}

/**
 * Hash of everything the review screen shows of the staged lines: a preview link and an Apply click are
 * good for this set only.
 *
 * @param array|null $store Optional loaded store.
 * @return string Empty string when no staged ops exist, else 64-char sha256.
 */
function wpbruecke_changeset_set_hash( $store = null ) {
	if ( null === $store ) {
		$store = wpbruecke_changeset_load();
	}
	$staged = array();
	foreach ( $store['ops'] as $op ) {
		if ( isset( $op['state'] ) && 'staged' === $op['state'] ) {
			$staged[] = array(
				'id'         => $op['id'],
				'kind'       => $op['kind'],
				'key'        => $op['key'],
				'value'      => $op['value'],
				'before'     => isset( $op['base']['hash'] ) ? $op['base']['hash'] : '',
				'depends_on' => isset( $op['depends_on'] ) ? $op['depends_on'] : array(),
			);
		}
	}
	if ( empty( $staged ) ) {
		return '';
	}
	return wpbruecke_changeset_hash( $staged );
}

/**
 * Fill in the words and the before/after of an op from its kind.
 *
 * @param array $op   Op.
 * @param array $spec Kind spec.
 * @return array
 */
function wpbruecke_changeset_describe( $op, $spec ) {
	$desc = call_user_func( $spec['describe'], $op );
	if ( is_array( $desc ) ) {
		$op['words']        = isset( $desc['words'] ) ? (string) $desc['words'] : (string) $op['kind'];
		$op['before_after'] = isset( $desc['before_after'] ) && is_array( $desc['before_after'] ) ? $desc['before_after'] : array();
	}
	return $op;
}

/**
 * Replace the secret fields inside a value.
 *
 * @param mixed    $value Value.
 * @param string[] $keys  Names of secret fields.
 * @return mixed
 */
function wpbruecke_changeset_redact_fields( $value, $keys ) {
	foreach ( is_array( $value ) ? $value : array() as $name => $part ) {
		$value[ $name ] = in_array( $name, $keys, true ) ? '[redacted]' : wpbruecke_changeset_redact_fields( $part, $keys );
	}
	return $value;
}

/**
 * The op as an answer or the screen may show it. Only the kind says what is secret (secret_keys, public_value):
 * whoever stages a line picks its key, so a key never hides anything by its name.
 *
 * @param array $op Op array.
 * @return array
 */
function wpbruecke_changeset_redact_op( $op ) {
	$spec = wpbruecke_changeset_get_kind( isset( $op['kind'] ) ? $op['kind'] : '' );
	if ( ! $spec ) {
		// Nobody can say what is secret in it, and Apply refuses it.
		$op['value']         = '[redacted]';
		$op['base']['value'] = '[redacted]';
		$op['read_back']     = '[redacted]';
		$op['before_after']  = array();
		$op['words']         = $op['kind'];
		return $op;
	}
	if ( ! empty( $spec['public_value'] ) ) {
		$op['base']['value'] = call_user_func( $spec['public_value'], $op['base']['value'] );
		$op['read_back']     = call_user_func( $spec['public_value'], $op['read_back'] );
	}
	if ( $spec['secret_keys'] ) {
		// As one field named like the op, so a key that is itself secret is covered too.
		$held = wpbruecke_changeset_redact_fields(
			array(
				array( $op['key'] => $op['value'] ),
				array( $op['key'] => $op['base']['value'] ),
				array( $op['key'] => $op['read_back'] ),
			),
			$spec['secret_keys']
		);
		$op['value']         = $held[0][ $op['key'] ];
		$op['base']['value'] = $held[1][ $op['key'] ];
		$op['read_back']     = null === $op['read_back'] ? null : $held[2][ $op['key'] ];
		$op                  = wpbruecke_changeset_describe( $op, $spec );
	}
	return $op;
}

/**
 * Check live conflict state for one staged op without mutating the DB.
 *
 * @param array $op Op array.
 * @return array Annotated op with live_changed bool and conflict state if live drifted.
 */
function wpbruecke_changeset_annotate_op( $op ) {
	$spec = wpbruecke_changeset_get_kind( isset( $op['kind'] ) ? $op['kind'] : '' );
	// Always re-render words/before_after/needs from the PHP kind table + sanitized stored payload (R3).
	if ( $spec ) {
		$op['needs'] = $spec['needs'];
		$op          = wpbruecke_changeset_describe( $op, $spec );
		if ( ! empty( $spec['warning'] ) ) {
			$op['warning'] = call_user_func( $spec['warning'], $op );
		}
	}
	$op['live_changed'] = false;
	if ( $spec && 'staged' === $op['state'] ) {
		$live      = call_user_func( $spec['read_live'], $op['key'] );
		$live_hash = wpbruecke_changeset_hash( $live );
		$base_hash = isset( $op['base']['hash'] ) ? (string) $op['base']['hash'] : '';
		if ( '' !== $base_hash && $live_hash !== $base_hash ) {
			$op['live_changed'] = true;
			$op['state']        = 'conflict';
			$op['error']        = __( 'changed on the site since Hermes staged this', 'wpbruecke-connector' );
		}
	}
	return $op;
}

/**
 * Build the public API view of the change set (safe for GET & reader role, R51).
 *
 * @param array|null $store Optional store.
 * @return array
 */
function wpbruecke_changeset_get( $store = null ) {
	if ( null === $store ) {
		$store = wpbruecke_changeset_load();
	}
	$ops = array();
	foreach ( $store['ops'] as $op ) {
		// Looked for in the real value: what is hidden from view is named all the same.
		$open           = wpbruecke_changeset_is_open( $op );
		$op['contains'] = $open ? wpbruecke_markup_names( $op['value'] ) : array();
		$op['markup']   = $open && wpbruecke_markup_present( $op['value'] );
		$ops[]          = wpbruecke_changeset_redact_op( wpbruecke_changeset_annotate_op( $op ) );
	}
	$snapshots = array();
	foreach ( $store['snapshots'] as $snap ) {
		$lines = array();
		foreach ( (array) $snap['lines'] as $line ) {
			$lines[] = array(
				'op'         => $line['op'],
				'kind'       => isset( $line['kind'] ) ? $line['kind'] : '',
				'key'        => isset( $line['key'] ) ? $line['key'] : '',
				'action'     => $line['action'],
				'created_id' => $line['created_id'],
				'after_hash' => $line['after_hash'],
			);
		}
		$snapshots[] = array(
			'at'    => $snap['at'],
			'by'    => $snap['by'],
			'ops'   => $snap['ops'],
			'lines' => $lines,
			'tried' => ! empty( $snap['tried'] ),
		);
	}
	return array(
		'run'             => $store['run'],
		'ops'             => $ops,
		'snapshots'       => $snapshots,
		'set_hash'        => wpbruecke_changeset_set_hash( $store ),
		'review_url'      => function_exists( 'wpbruecke_review_url' ) ? wpbruecke_review_url() : admin_url( 'admin.php?page=wpbruecke-review' ),
		'available_kinds' => wpbruecke_changeset_kind_names(),
	);
}

/**
 * HTML as the current user may save it in a post: without unfiltered_html, WordPress' post filter runs over it.
 * Apply writes with the administrator's rights, so the filter has to run while the staging user is known.
 *
 * @param string $html HTML or block markup.
 * @return string
 */
function wpbruecke_changeset_user_html( $html ) {
	return current_user_can( 'unfiltered_html' ) ? $html : wp_kses_post( $html );
}

/**
 * Stage one or more operations into the change-set store (R3: PHP is the sole authority).
 *
 * Any client-supplied words, needs, base, before_after, state, undo, read_back, or id are ignored.
 *
 * @param array       $raw_ops List of raw op arrays [{kind, key?, value, depends_on?}].
 * @param string|null $run     Optional build run id.
 * @return array|WP_Error
 */
function wpbruecke_changeset_stage( $raw_ops, $run = null ) {
	if ( ! is_array( $raw_ops ) || empty( $raw_ops ) ) {
		return new WP_Error( 'wpbruecke_bad_ops', __( 'Stage requires a non-empty list of operations.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
	}
	if ( count( $raw_ops ) > 50 ) {
		return new WP_Error( 'wpbruecke_too_many_ops', __( 'At most 50 operations may be staged in one request.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
	}
	$lock = WPBruecke_Changeset_Lock::take();
	if ( is_wp_error( $lock ) ) {
		return $lock;
	}
	$store      = wpbruecke_changeset_load();
	$staged_ids = array();
	$new_ops    = array();

	foreach ( $raw_ops as $idx => $raw ) {
		if ( ! is_array( $raw ) ) {
			return new WP_Error( 'wpbruecke_bad_op', sprintf( 'Operation at index %d must be an object.', $idx ), array( 'status' => 400 ) );
		}
		$kind = isset( $raw['kind'] ) && is_string( $raw['kind'] ) ? trim( $raw['kind'] ) : '';
		$spec = wpbruecke_changeset_get_kind( $kind );
		if ( ! $spec ) {
			return new WP_Error(
				'wpbruecke_unknown_kind',
				sprintf( 'Unknown change-set kind %s.', $kind ),
				array( 'status' => 400 )
			);
		}
		if ( ! empty( $spec['available'] ) ) {
			$avail = call_user_func( $spec['available'] );
			if ( is_wp_error( $avail ) ) {
				return $avail;
			}
			if ( true !== $avail ) {
				return new WP_Error( 'wpbruecke_kind_unavailable', sprintf( 'Change-set kind %s is not available on this site.', $kind ), array( 'status' => 409 ) );
			}
		}
		if ( ! array_key_exists( 'value', $raw ) ) {
			return new WP_Error( 'wpbruecke_missing_value', sprintf( 'Operation %s requires a value.', $kind ), array( 'status' => 400 ) );
		}
		$raw_key = isset( $raw['key'] ) && is_scalar( $raw['key'] ) ? trim( (string) $raw['key'] ) : '';
		$valid   = call_user_func( $spec['validate'], $raw_key, $raw['value'] );
		if ( is_wp_error( $valid ) ) {
			return $valid;
		}
		$clean_key   = $raw_key;
		$clean_value = $raw['value'];
		if ( is_array( $valid ) ) {
			if ( array_key_exists( 'key', $valid ) ) {
				$clean_key = (string) $valid['key'];
			}
			if ( array_key_exists( 'value', $valid ) ) {
				$clean_value = $valid['value'];
			}
		}
		$depends_on = array();
		if ( isset( $raw['depends_on'] ) ) {
			if ( ! is_array( $raw['depends_on'] ) ) {
				return new WP_Error( 'wpbruecke_bad_depends_on', 'depends_on must be an array of op ids.', array( 'status' => 400 ) );
			}
			foreach ( $raw['depends_on'] as $dep ) {
				if ( ! is_string( $dep ) || ! preg_match( '/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/', $dep ) ) {
					return new WP_Error( 'wpbruecke_bad_depends_on', 'Each depends_on entry must be a valid op id.', array( 'status' => 400 ) );
				}
				$depends_on[] = $dep;
			}
		}
		// Read live baseline strictly on the server (R3).
		$live      = call_user_func( $spec['read_live'], $clean_key );
		$base_hash = wpbruecke_changeset_hash( $live );
		$undo_mode = $spec['undo'];
		if ( ! empty( $spec['undo_mode'] ) ) {
			$undo_mode = (string) call_user_func( $spec['undo_mode'], $clean_key, $clean_value );
		}
		$sent = isset( $raw['value']['content'] ) ? $raw['value']['content'] : $raw['value'];
		$kept = isset( $clean_value['content'] ) ? $clean_value['content'] : $clean_value;
		$cut  = is_string( $sent ) && is_string( $kept ) && $sent !== $kept && wpbruecke_markup_present( $sent );
		$op   = array(
			'id'           => wpbruecke_changeset_new_op_id(),
			'kind'         => $kind,
			'key'          => $clean_key,
			'value'        => $clean_value,
			'base'         => array(
				'hash'  => $base_hash,
				'value' => $live,
			),
			'needs'        => $spec['needs'],
			'words'        => '',
			'before_after' => array(),
			'depends_on'   => array_values( array_unique( $depends_on ) ),
			'staged_at'    => gmdate( 'c' ),
			'staged_by'    => function_exists( 'get_current_user_id' ) ? (int) get_current_user_id() : 0,
			'state'        => 'staged',
			'error'        => null,
			'undo'         => $undo_mode,
			'read_back'    => null,
			'warning'      => null,
			'filtered'     => $cut,
			'removed'      => $cut ? wpbruecke_markup_removed( $sent, $kept ) : array(),
		);
		$op = wpbruecke_changeset_describe( $op, $spec );
		if ( ! empty( $spec['warning'] ) ) {
			$op['warning'] = call_user_func( $spec['warning'], $op );
		}
		$new_ops[] = $op;
	}

	// Merge into store: replace an existing staged/conflict op with the same (kind, key).
	foreach ( $new_ops as $op ) {
		$replaced = false;
		foreach ( $store['ops'] as $i => $existing ) {
			if ( wpbruecke_changeset_is_open( $existing )
				&& $existing['kind'] === $op['kind']
				&& $existing['key'] === $op['key'] ) {
				$op['id']         = $existing['id'];
				$store['ops'][ $i ] = $op;
				$replaced         = true;
				break;
			}
		}
		if ( ! $replaced ) {
			$store['ops'][] = $op;
		}
		$staged_ids[] = $op['id'];
		wpbruecke_changeset_log( 'stage', $op['id'], $op['kind'], $op['key'], 'ok' );
	}

	if ( count( array_filter( $store['ops'], 'wpbruecke_changeset_is_open' ) ) > WPBRUECKE_CHANGESET_MAX_OPS ) {
		return new WP_Error( 'wpbruecke_store_full', __( 'More than 200 lines would be waiting for review. Apply or discard some on the WPBrücke Review screen first.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
	}
	// Verify there is no dependency cycle among staged ops.
	$staged_only = array_values(
		array_filter(
			$store['ops'],
			function ( $o ) {
				return 'staged' === $o['state'];
			}
		)
	);
	$sorted = wpbruecke_changeset_sort_ops( $staged_only );
	if ( is_wp_error( $sorted ) ) {
		return $sorted;
	}

	if ( null !== $run && '' !== $run ) {
		$store['run'] = sanitize_text_field( (string) $run );
	}
	wpbruecke_changeset_save( $store );
	$view               = wpbruecke_changeset_get( $store );
	$view['ok']         = true;
	$view['staged_ids'] = $staged_ids;
	return $view;
}

/**
 * Remove one staged operation by op id (REST DELETE /changeset/{op}).
 *
 * @param string $op_id Op id.
 * @return array|WP_Error
 */
function wpbruecke_changeset_remove( $op_id ) {
	$lock = WPBruecke_Changeset_Lock::take();
	if ( is_wp_error( $lock ) ) {
		return $lock;
	}
	$op_id = trim( (string) $op_id );
	$store = wpbruecke_changeset_load();
	$found = -1;
	foreach ( $store['ops'] as $i => $op ) {
		if ( $op['id'] === $op_id ) {
			$found = $i;
			break;
		}
	}
	if ( $found < 0 ) {
		return new WP_Error( 'wpbruecke_op_not_found', sprintf( 'No operation %s in the change set.', $op_id ), array( 'status' => 404 ) );
	}
	$target = $store['ops'][ $found ];
	if ( ! wpbruecke_changeset_is_open( $target ) ) {
		return new WP_Error( 'wpbruecke_op_not_staged', __( 'Only staged operations can be removed.', 'wpbruecke-connector' ), array( 'status' => 409 ) );
	}
	wpbruecke_staged_font_cleanup_for_op( $target );
	array_splice( $store['ops'], $found, 1 );
	wpbruecke_changeset_save( $store );
	wpbruecke_changeset_log( 'remove', $op_id, $target['kind'], $target['key'], 'ok' );
	$view            = wpbruecke_changeset_get( $store );
	$view['ok']      = true;
	$view['removed'] = $op_id;
	return $view;
}

/**
 * Clear every staged operation (REST DELETE /changeset). Applied history and snapshots stay.
 *
 * @return array|WP_Error
 */
function wpbruecke_changeset_clear() {
	$lock = WPBruecke_Changeset_Lock::take();
	if ( is_wp_error( $lock ) ) {
		return $lock;
	}
	$store   = wpbruecke_changeset_load();
	$cleared = 0;
	$kept    = array();
	foreach ( $store['ops'] as $op ) {
		if ( wpbruecke_changeset_is_open( $op ) ) {
			wpbruecke_staged_font_cleanup_for_op( $op );
			$cleared++;
			wpbruecke_changeset_log( 'clear', $op['id'], $op['kind'], $op['key'], 'ok' );
		} else {
			$kept[] = $op;
		}
	}
	$store['ops'] = $kept;
	wpbruecke_changeset_save( $store );
	$view            = wpbruecke_changeset_get( $store );
	$view['ok']      = true;
	$view['cleared'] = $cleared;
	return $view;
}

/**
 * Discard staged operations from the review screen (all staged, or selected op ids).
 *
 * @param string[]|null $selected_ids Null for all staged ops, or list of op ids.
 * @param string|null   $seen_hash    The set hash of the screen the person clicked on; null when no screen was involved.
 * @return array|WP_Error
 */
function wpbruecke_changeset_discard( $selected_ids = null, $seen_hash = null ) {
	$lock = WPBruecke_Changeset_Lock::take();
	if ( is_wp_error( $lock ) ) {
		return $lock;
	}
	$store     = wpbruecke_changeset_load();
	$discarded = array();
	if ( null !== $seen_hash && ! hash_equals( wpbruecke_changeset_set_hash( $store ), (string) $seen_hash ) ) {
		return new WP_Error( 'wpbruecke_set_changed', __( 'The staged changes are not the ones on the screen any more.', 'wpbruecke-connector' ) );
	}
	foreach ( $store['ops'] as $i => $op ) {
		if ( ! wpbruecke_changeset_is_open( $op ) ) {
			continue;
		}
		if ( null !== $selected_ids && ! in_array( $op['id'], $selected_ids, true ) ) {
			continue;
		}
		wpbruecke_staged_font_cleanup_for_op( $op );
		$store['ops'][ $i ]['state'] = 'discarded';
		$discarded[]                 = $op['id'];
		wpbruecke_changeset_log( 'discard', $op['id'], $op['kind'], $op['key'], 'ok' );
	}
	wpbruecke_changeset_save( $store );
	return array(
		'discarded' => $discarded,
	);
}

/**
 * Clear theme and builder dynamic CSS caches after Apply or Undo.
 *
 * @param string[] $kinds Kinds that were modified.
 */
function wpbruecke_changeset_clear_caches( $kinds = array() ) {
	delete_option( 'generate_dynamic_css_output' );
	delete_option( 'generate_dynamic_css_cached_version' );
	$gp_data = get_option( 'generatepress_dynamic_css_data' );
	if ( is_array( $gp_data ) && isset( $gp_data['updated_time'] ) ) {
		unset( $gp_data['updated_time'] );
		update_option( 'generatepress_dynamic_css_data', $gp_data );
	}
	if ( function_exists( 'generate_update_dynamic_css_cache' ) ) {
		generate_update_dynamic_css_cache();
	}
	if ( class_exists( 'GenerateBlocks_Pro_Enqueue_Styles' ) && method_exists( 'GenerateBlocks_Pro_Enqueue_Styles', 'get_instance' ) ) {
		$gb_inst = GenerateBlocks_Pro_Enqueue_Styles::get_instance();
		if ( is_object( $gb_inst ) && method_exists( $gb_inst, 'build_css' ) ) {
			$gb_inst->build_css();
		}
	}
	if ( in_array( 'gb_overlay', $kinds, true ) ) {
		if ( function_exists( 'generateblocks_pro_clear_overlay_cache' ) ) {
			generateblocks_pro_clear_overlay_cache();
		} else {
			delete_option( 'generateblocks_active_overlays' );
		}
	}
	if ( in_array( 'gp_font', $kinds, true ) && class_exists( 'GeneratePress_Pro_Font_Library' ) && method_exists( 'GeneratePress_Pro_Font_Library', 'build_css_file' ) ) {
		GeneratePress_Pro_Font_Library::build_css_file();
	}
}

/**
 * Check whether the current WordPress user holds every capability in $needs.
 *
 * @param string[] $needs Required capabilities.
 * @return string[] Missing capability names (empty if allowed).
 */
function wpbruecke_changeset_missing_caps( $needs ) {
	$missing = array();
	foreach ( (array) $needs as $cap ) {
		if ( ! current_user_can( $cap ) ) {
			$missing[] = $cap;
		}
	}
	return $missing;
}

/**
 * Apply staged operations with the clicking person's own capabilities per line.
 *
 * Must only be invoked from admin-post.php after nonce verification.
 *
 * @param string[]|null $selected_ids Null for Apply all, or list of op ids for Apply selected.
 * @param string|null   $seen_hash    The set hash of the screen the person clicked on; null when no screen was involved.
 * @return array|WP_Error
 */
function wpbruecke_changeset_apply( $selected_ids = null, $seen_hash = null ) {
	$lock = WPBruecke_Changeset_Lock::take();
	if ( is_wp_error( $lock ) ) {
		return $lock;
	}
	$store      = wpbruecke_changeset_load();
	$all_staged = array();
	$by_id      = array();
	foreach ( $store['ops'] as $op ) {
		if ( 'staged' === $op['state'] ) {
			$all_staged[]      = $op;
			$by_id[ $op['id'] ] = $op;
		}
	}
	if ( empty( $all_staged ) ) {
		return new WP_Error( 'wpbruecke_nothing_staged', __( 'There are no staged changes to apply.', 'wpbruecke-connector' ) );
	}
	if ( null !== $seen_hash && ! hash_equals( wpbruecke_changeset_set_hash( $store ), (string) $seen_hash ) ) {
		return new WP_Error( 'wpbruecke_set_changed', __( 'The staged changes are not the ones on the screen any more.', 'wpbruecke-connector' ) );
	}

	if ( null !== $selected_ids ) {
		$selected_set = array();
		foreach ( (array) $selected_ids as $sid ) {
			$sid = trim( (string) $sid );
			if ( isset( $by_id[ $sid ] ) ) {
				$selected_set[ $sid ] = true;
			}
		}
		if ( empty( $selected_set ) ) {
			return new WP_Error( 'wpbruecke_nothing_selected', __( 'No staged lines were selected.', 'wpbruecke-connector' ) );
		}
		// Check dependencies: refuse if a selected line depends on an unselected staged line (RS51).
		$missing_deps = array();
		foreach ( array_keys( $selected_set ) as $sid ) {
			$deps = wpbruecke_changeset_effective_deps( $by_id[ $sid ], $by_id );
			foreach ( $deps as $dep_id ) {
				if ( isset( $by_id[ $dep_id ] ) && empty( $selected_set[ $dep_id ] ) ) {
					$missing_deps[ $dep_id ] = $by_id[ $dep_id ]['words'] ? $by_id[ $dep_id ]['words'] : $dep_id;
				}
			}
		}
		if ( ! empty( $missing_deps ) ) {
			return new WP_Error(
				'wpbruecke_missing_dependency',
				sprintf(
					/* translators: %s: comma-separated dependency labels */
					__( 'Selected changes depend on unselected staged lines: %s.', 'wpbruecke-connector' ),
					implode( ', ', array_values( $missing_deps ) )
				),
				array( 'missing' => array_keys( $missing_deps ) )
			);
		}
		$candidates = array();
		foreach ( $all_staged as $op ) {
			if ( ! empty( $selected_set[ $op['id'] ] ) ) {
				$candidates[] = $op;
			}
		}
	} else {
		$candidates = $all_staged;
	}

	$sorted = wpbruecke_changeset_sort_ops( $candidates );
	if ( is_wp_error( $sorted ) ) {
		return $sorted;
	}

	// Index store ops by id for direct updates.
	$index_by_id = array();
	foreach ( $store['ops'] as $i => $op ) {
		$index_by_id[ $op['id'] ] = $i;
	}

	$applied          = array();
	$skipped_denied   = array();
	$skipped_conflict = array();
	$failed           = array();
	$touched_kinds    = array();
	$not_applied_ids  = array();
	$snapshot         = count( $store['snapshots'] );

	foreach ( $sorted as $op ) {
		$id   = $op['id'];
		$idx  = $index_by_id[ $id ];
		$spec = wpbruecke_changeset_get_kind( $op['kind'] );
		if ( ! $spec ) {
			$store['ops'][ $idx ]['state'] = 'failed';
			$store['ops'][ $idx ]['error'] = 'Unknown change-set kind.';
			$failed[]                      = $id;
			$not_applied_ids[ $id ]        = true;
			wpbruecke_changeset_log( 'apply', $id, $op['kind'], $op['key'], 'failed', 'unknown kind' );
			continue;
		}

		// Skip if an earlier dependency in this batch did not apply.
		$dep_blocked = false;
		foreach ( wpbruecke_changeset_effective_deps( $op, $by_id ) as $dep_id ) {
			if ( ! empty( $not_applied_ids[ $dep_id ] ) ) {
				$dep_blocked = true;
				break;
			}
		}
		if ( $dep_blocked ) {
			$store['ops'][ $idx ]['error'] = __( 'Skipped because a dependency was not applied.', 'wpbruecke-connector' );
			$failed[]                      = $id;
			$not_applied_ids[ $id ]        = true;
			wpbruecke_changeset_log( 'apply', $id, $op['kind'], $op['key'], 'skipped', 'dependency not applied' );
			continue;
		}

		// 1. Per-line capability check on the clicking person (R1, R2).
		$missing_caps = wpbruecke_changeset_missing_caps( $spec['needs'] );
		if ( ! empty( $missing_caps ) ) {
			$msg                           = sprintf( 'Missing required capability: %s.', implode( ', ', $missing_caps ) );
			$skipped_denied[ $id ]         = $missing_caps;
			$not_applied_ids[ $id ]        = true;
			wpbruecke_changeset_log( 'apply', $id, $op['kind'], $op['key'], 'denied', $msg );
			continue;
		}

		// 2. Availability check.
		if ( ! empty( $spec['available'] ) ) {
			$avail = call_user_func( $spec['available'] );
			if ( is_wp_error( $avail ) || true !== $avail ) {
				$msg                           = is_wp_error( $avail ) ? $avail->get_error_message() : 'Kind unavailable.';
				$store['ops'][ $idx ]['state'] = 'failed';
				$store['ops'][ $idx ]['error'] = $msg;
				$failed[]                      = $id;
				$not_applied_ids[ $id ]        = true;
				wpbruecke_changeset_log( 'apply', $id, $op['kind'], $op['key'], 'failed', $msg );
				continue;
			}
		}

		// 3. Re-validate at Apply time (e.g. R2 custom_css </style defense in depth).
		$valid = call_user_func( $spec['validate'], $op['key'], $op['value'] );
		if ( is_wp_error( $valid ) ) {
			$store['ops'][ $idx ]['state'] = 'failed';
			$store['ops'][ $idx ]['error'] = $valid->get_error_message();
			$failed[]                      = $id;
			$not_applied_ids[ $id ]        = true;
			wpbruecke_changeset_log( 'apply', $id, $op['kind'], $op['key'], 'failed', $valid->get_error_message() );
			continue;
		}

		// 4. Live conflict check against staged base hash.
		$live      = call_user_func( $spec['read_live'], $op['key'] );
		$live_hash = wpbruecke_changeset_hash( $live );
		$base_hash = isset( $op['base']['hash'] ) ? (string) $op['base']['hash'] : '';
		if ( '' !== $base_hash && $live_hash !== $base_hash ) {
			$msg                           = __( 'changed on the site since Hermes staged this', 'wpbruecke-connector' );
			$store['ops'][ $idx ]['state'] = 'conflict';
			$store['ops'][ $idx ]['error'] = $msg;
			$skipped_conflict[]            = $id;
			$not_applied_ids[ $id ]        = true;
			wpbruecke_changeset_log( 'apply', $id, $op['kind'], $op['key'], 'conflict', $msg );
			continue;
		}

		// 5. Execute through the owning WordPress API.
		try {
			$res = call_user_func( $spec['apply'], $op );
		} catch ( Throwable $e ) {
			$res = new WP_Error( 'wpbruecke_apply_error', $e->getMessage() );
		}
		if ( is_wp_error( $res ) ) {
			$store['ops'][ $idx ]['state'] = 'failed';
			$store['ops'][ $idx ]['error'] = $res->get_error_message();
			$failed[]                      = $id;
			$not_applied_ids[ $id ]        = true;
			wpbruecke_changeset_log( 'apply', $id, $op['kind'], $op['key'], 'failed', $res->get_error_message() );
			continue;
		}

		$read_back  = ( is_array( $res ) && array_key_exists( 'read_back', $res ) )
			? $res['read_back']
			: call_user_func( $spec['read_live'], $op['key'] );
		$after_hash = wpbruecke_changeset_hash( $read_back );
		$before_val = ( is_array( $res ) && array_key_exists( 'before', $res ) ) ? $res['before'] : $live;
		$action     = ( is_array( $res ) && ! empty( $res['action'] ) ) ? (string) $res['action'] : 'update';
		$created_id = ( is_array( $res ) && isset( $res['created_id'] ) && null !== $res['created_id'] ) ? (int) $res['created_id'] : null;

		$store['ops'][ $idx ]['state']      = 'applied';
		$store['ops'][ $idx ]['error']      = null;
		$store['ops'][ $idx ]['read_back']  = $read_back;
		$store['ops'][ $idx ]['applied_at'] = gmdate( 'c' );
		$store['ops'][ $idx ]['applied_by'] = (int) get_current_user_id();

		$applied[]       = $id;
		$touched_kinds[] = $op['kind'];
		if ( ! isset( $store['snapshots'][ $snapshot ] ) ) {
			$store['snapshots'][ $snapshot ] = array(
				'at'    => gmdate( 'c' ),
				'by'    => (int) get_current_user_id(),
				'ops'   => array(),
				'lines' => array(),
			);
		}
		$store['snapshots'][ $snapshot ]['ops'][]   = $id;
		$store['snapshots'][ $snapshot ]['lines'][] = array(
			'op'         => $id,
			'kind'       => $op['kind'],
			'key'        => $op['key'],
			'action'     => $action,
			'before'     => $before_val,
			'created_id' => $created_id,
			'after_hash' => $after_hash,
		);
		// Saved line by line: when the next one hits a time limit, this one still has its Undo.
		wpbruecke_changeset_save( $store );
		wpbruecke_changeset_log( 'apply', $id, $op['kind'], $op['key'], 'ok' );
	}

	wpbruecke_changeset_save( $store );
	if ( ! empty( $applied ) ) {
		wpbruecke_changeset_clear_caches( array_unique( $touched_kinds ) );
	}

	if ( empty( $applied ) && ! empty( $skipped_denied ) && empty( $skipped_conflict ) && empty( $failed ) ) {
		return new WP_Error(
			'wpbruecke_denied',
			__( 'Your WordPress user lacks the required capabilities for these changes.', 'wpbruecke-connector' ),
			array( 'denied' => $skipped_denied )
		);
	}

	return array(
		'applied'          => $applied,
		'skipped_denied'   => $skipped_denied,
		'skipped_conflict' => $skipped_conflict,
		'failed'           => $failed,
	);
}

/**
 * Hash of the Applies that can be undone, newest state included. The Undo button carries it, so one click
 * undoes once: after it, the list is another one.
 *
 * @param array $snapshots Snapshots, from the store or from wpbruecke_changeset_get().
 * @return string
 */
function wpbruecke_changeset_undo_hash( $snapshots ) {
	$list = array();
	foreach ( $snapshots as $snapshot ) {
		$list[] = array( $snapshot['at'], $snapshot['ops'], ! empty( $snapshot['tried'] ) );
	}
	return wpbruecke_changeset_hash( $list );
}

/**
 * Undo the last Apply on the stack.
 *
 * A line is restored while the site still has the value the Apply wrote. A line that is not restored
 * (edited by hand since, its plugin is off, the write failed) stays on the stack, and the next Undo tries
 * it again. When such a leftover is all there is on top and still cannot be restored, that next Undo goes on
 * to the Apply before it.
 *
 * @param string|null $seen_hash The undo hash of the screen the person clicked on; null when no screen was involved.
 * @return array|WP_Error
 */
function wpbruecke_changeset_undo( $seen_hash = null ) {
	$lock = WPBruecke_Changeset_Lock::take();
	if ( is_wp_error( $lock ) ) {
		return $lock;
	}
	$store = wpbruecke_changeset_load();
	if ( empty( $store['snapshots'] ) ) {
		return new WP_Error( 'wpbruecke_nothing_to_undo', __( 'There is no applied change set to undo.', 'wpbruecke-connector' ) );
	}
	if ( null !== $seen_hash && ! hash_equals( wpbruecke_changeset_undo_hash( $store['snapshots'] ), (string) $seen_hash ) ) {
		return new WP_Error( 'wpbruecke_undo_changed', __( 'The applied changes are not the ones on the screen any more.', 'wpbruecke-connector' ) );
	}
	$undone         = array();
	$skipped_edited = array();
	$failed         = array();
	for ( $at = count( $store['snapshots'] ) - 1; $at >= 0; $at-- ) {
		$leftover = ! empty( $store['snapshots'][ $at ]['tried'] );
		$res      = wpbruecke_changeset_undo_snapshot( $store, $at );
		if ( is_wp_error( $res ) ) {
			return $res;
		}
		$undone         = $res['undone'];
		$skipped_edited = array_merge( $skipped_edited, $res['skipped_edited'] );
		$failed         = array_merge( $failed, $res['failed'] );
		if ( ! $leftover || $undone ) {
			break;
		}
	}

	$earlier = array();
	foreach ( $store['snapshots'] as $snap ) {
		foreach ( (array) $snap['ops'] as $oid ) {
			$earlier[] = $oid;
		}
	}
	return array(
		'undone'              => $undone,
		'skipped_edited'      => $skipped_edited,
		'failed'              => $failed,
		'remaining_snapshots' => count( $store['snapshots'] ),
		'earlier_applied'     => $earlier,
	);
}

/**
 * Restore the lines of one Apply, last one first, and take each restored line off the stack.
 *
 * @param array $store Store (by ref).
 * @param int   $at    Index of the snapshot.
 * @return array{undone:string[],skipped_edited:array[],failed:array[]}|WP_Error
 */
function wpbruecke_changeset_undo_snapshot( &$store, $at ) {
	$lines       = isset( $store['snapshots'][ $at ]['lines'] ) ? (array) $store['snapshots'][ $at ]['lines'] : array();
	$index_by_id = array();
	foreach ( $store['ops'] as $i => $op ) {
		$index_by_id[ $op['id'] ] = $i;
	}

	// If the user lacks a right for any line, nothing is touched.
	$denied = array();
	foreach ( $lines as $line ) {
		$spec    = wpbruecke_changeset_get_kind( isset( $line['kind'] ) ? $line['kind'] : '' );
		$missing = $spec ? wpbruecke_changeset_missing_caps( $spec['needs'] ) : array();
		if ( ! empty( $missing ) ) {
			$denied[ $line['op'] ] = $missing;
		}
	}
	if ( ! empty( $denied ) ) {
		foreach ( $denied as $op_id => $caps ) {
			wpbruecke_changeset_log( 'undo', $op_id, '', '', 'denied', 'Missing required capability: ' . implode( ', ', $caps ) );
		}
		return new WP_Error(
			'wpbruecke_denied',
			__( 'Your WordPress user lacks the required capabilities to undo this apply.', 'wpbruecke-connector' ),
			array( 'denied' => $denied )
		);
	}

	$store['snapshots'][ $at ]['tried'] = true;

	$out           = array(
		'undone'         => array(),
		'skipped_edited' => array(),
		'failed'         => array(),
	);
	$touched_kinds = array();
	foreach ( array_reverse( $lines, true ) as $n => $line ) {
		$op_id = $line['op'];
		$kind  = isset( $line['kind'] ) ? $line['kind'] : '';
		$key   = isset( $line['key'] ) ? $line['key'] : '';
		$spec  = wpbruecke_changeset_get_kind( $kind );
		$op    = isset( $index_by_id[ $op_id ] ) ? $store['ops'][ $index_by_id[ $op_id ] ] : array(
			'id'   => $op_id,
			'kind' => $kind,
			'key'  => $key,
		);

		$error = '';
		$res   = null;
		$avail = $spec && ! empty( $spec['available'] ) ? call_user_func( $spec['available'] ) : true;
		if ( ! $spec || empty( $spec['undo_op'] ) || true !== $avail ) {
			$error = is_wp_error( $avail ) ? $avail->get_error_message() : __( 'the plugin it belongs to is not active', 'wpbruecke-connector' );
		} elseif ( ! empty( $line['after_hash'] ) && wpbruecke_changeset_hash( call_user_func( $spec['read_live'], $key ) ) !== $line['after_hash'] ) {
			$out['skipped_edited'][] = array(
				'op'     => $op_id,
				'kind'   => $kind,
				'key'    => $key,
				'words'  => isset( $op['words'] ) ? $op['words'] : $kind,
				'reason' => __( 'changed after the Apply; left as it is', 'wpbruecke-connector' ),
			);
			wpbruecke_changeset_log( 'undo', $op_id, $kind, $key, 'skipped', 'changed after the Apply; left as it is' );
			continue;
		} else {
			try {
				$res = call_user_func( $spec['undo_op'], $op, $line );
			} catch ( Throwable $e ) {
				$res = new WP_Error( 'wpbruecke_undo_error', $e->getMessage() );
			}
			$error = is_wp_error( $res ) ? $res->get_error_message() : '';
		}
		if ( '' !== $error ) {
			$out['failed'][] = array(
				'op'     => $op_id,
				'kind'   => $kind,
				'key'    => $key,
				'words'  => isset( $op['words'] ) ? $op['words'] : $kind,
				'reason' => $error,
			);
			wpbruecke_changeset_log( 'undo', $op_id, $kind, $key, 'failed', $error );
			continue;
		}

		if ( isset( $index_by_id[ $op_id ] ) ) {
			$i = $index_by_id[ $op_id ];

			$store['ops'][ $i ]['state']     = 'undone';
			$store['ops'][ $i ]['read_back'] = ( is_array( $res ) && array_key_exists( 'read_back', $res ) ) ? $res['read_back'] : call_user_func( $spec['read_live'], $key );
			$store['ops'][ $i ]['undone_at'] = gmdate( 'c' );
		}
		unset( $store['snapshots'][ $at ]['lines'][ $n ] );
		$store['snapshots'][ $at ]['ops'] = array_values( array_diff( (array) $store['snapshots'][ $at ]['ops'], array( $op_id ) ) );
		$out['undone'][]                  = $op_id;
		$touched_kinds[]                  = $kind;
		wpbruecke_changeset_save( $store );
		wpbruecke_changeset_log( 'undo', $op_id, $kind, $key, 'ok' );
	}

	$store['snapshots'][ $at ]['lines'] = array_values( $store['snapshots'][ $at ]['lines'] );
	if ( empty( $store['snapshots'][ $at ]['lines'] ) ) {
		array_splice( $store['snapshots'], $at, 1 );
	}
	wpbruecke_changeset_save( $store );
	if ( $touched_kinds ) {
		wpbruecke_changeset_clear_caches( array_unique( $touched_kinds ) );
	}
	return $out;
}

/* =========================================================================
 * Staged font file uploads (POST wpbruecke/v1/changeset/files, §6.6, RS54)
 * ========================================================================= */

define( 'WPBRUECKE_STAGED_FONTS_SUBDIR', 'wpbruecke-staged-fonts' );
define( 'WPBRUECKE_STAGED_FONT_MAX_BYTES', 2 * 1024 * 1024 );
define( 'WPBRUECKE_STAGED_FONT_MAX_FILES', 16 );

/**
 * Allowed font file extensions for staged font uploads.
 *
 * @return string[]
 */
function wpbruecke_staged_font_allowed_exts() {
	return array( 'woff2', 'woff', 'ttf', 'otf' );
}

/**
 * Initialize and return WP_Filesystem.
 *
 * @return WP_Filesystem_Base|null
 */
function wpbruecke_staged_fonts_filesystem() {
	if ( ! function_exists( 'WP_Filesystem' ) ) {
		require_once ABSPATH . 'wp-admin/includes/file.php';
	}
	global $wp_filesystem;
	if ( WP_Filesystem() && is_object( $wp_filesystem ) ) {
		return $wp_filesystem;
	}
	return null;
}

/**
 * Base directory for private staged font files (matches uninstall.php).
 *
 * @param bool $create Whether to create and protect the directory.
 * @return string|WP_Error
 */
function wpbruecke_staged_fonts_dir( $create = false ) {
	$uploads = wp_upload_dir();
	if ( ! is_array( $uploads ) || empty( $uploads['basedir'] ) ) {
		return new WP_Error( 'wpbruecke_upload_dir_error', __( 'Unable to resolve uploads directory.', 'wpbruecke-connector' ), array( 'status' => 500 ) );
	}
	$dir = trailingslashit( $uploads['basedir'] ) . WPBRUECKE_STAGED_FONTS_SUBDIR;
	if ( $create ) {
		if ( ! is_dir( $dir ) && ! wp_mkdir_p( $dir ) ) {
			return new WP_Error( 'wpbruecke_stage_dir_error', __( 'Unable to create staged fonts directory.', 'wpbruecke-connector' ), array( 'status' => 500 ) );
		}
		$fs = wpbruecke_staged_fonts_filesystem();
		if ( $fs ) {
			$chmod = defined( 'FS_CHMOD_FILE' ) ? FS_CHMOD_FILE : 0644;
			if ( ! $fs->exists( $dir . '/.htaccess' ) ) {
				$fs->put_contents( $dir . '/.htaccess', "Deny from all\n", $chmod );
			}
			if ( ! $fs->exists( $dir . '/index.php' ) ) {
				$fs->put_contents( $dir . '/index.php', "<?php\n// Silence is golden.\n", $chmod );
			}
		}
	}
	return $dir;
}

/**
 * Verify font file magic bytes match its declared extension (refuses scripts/HTML/PHP).
 *
 * @param string $raw Binary file bytes.
 * @param string $ext Lowercase extension (woff2|woff|ttf|otf).
 * @return bool
 */
function wpbruecke_staged_font_sniff_bytes( $raw, $ext ) {
	if ( ! is_string( $raw ) || strlen( $raw ) < 12 ) {
		return false;
	}
	$head4 = substr( $raw, 0, 4 );
	$trim  = ltrim( substr( $raw, 0, 32 ) );
	if ( 0 === stripos( $trim, '<?php' ) || 0 === stripos( $trim, '<?' ) || 0 === stripos( $trim, '<html' ) || 0 === stripos( $trim, '<svg' ) || 0 === stripos( $trim, '<script' ) ) {
		return false;
	}
	if ( 'woff2' === $ext ) {
		return 'wOF2' === $head4;
	}
	if ( 'woff' === $ext ) {
		return 'wOFF' === $head4;
	}
	if ( 'otf' === $ext ) {
		return 'OTTO' === $head4;
	}
	if ( 'ttf' === $ext ) {
		return "\x00\x01\x00\x00" === $head4 || 'true' === $head4 || 'typ1' === $head4;
	}
	return false;
}

/**
 * Resolve a staged font file_ref ("<token>/<filename.woff2>") to its verified on-disk path.
 *
 * @param string $ref Staged font file reference.
 * @return string|WP_Error
 */
function wpbruecke_staged_font_resolve_ref( $ref ) {
	$ref = trim( (string) $ref );
	if ( ! preg_match( '/^([a-z0-9_-]{8,40})\/([A-Za-z0-9._-]{1,120}\.(woff2|woff|ttf|otf))$/i', $ref, $m ) ) {
		return new WP_Error( 'wpbruecke_bad_font_ref', __( 'Invalid staged font file reference.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
	}
	$token = $m[1];
	$file  = $m[2];
	if ( false !== strpos( $file, '..' ) ) {
		return new WP_Error( 'wpbruecke_bad_font_ref', __( 'Invalid staged font filename.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
	}
	$base = wpbruecke_staged_fonts_dir( false );
	if ( is_wp_error( $base ) ) {
		return $base;
	}
	$path = trailingslashit( $base ) . $token . '/' . $file;
	if ( ! is_file( $path ) || ! is_readable( $path ) ) {
		return new WP_Error( 'wpbruecke_font_ref_missing', sprintf( 'Staged font file %s was not found.', $ref ), array( 'status' => 400 ) );
	}
	return $path;
}

/**
 * Delete one staged font token directory using WP_Filesystem.
 *
 * @param string $token Staging token.
 */
function wpbruecke_staged_font_cleanup_token( $token ) {
	$token = trim( (string) $token );
	if ( ! preg_match( '/^[a-z0-9_-]{8,40}$/', $token ) ) {
		return;
	}
	$base = wpbruecke_staged_fonts_dir( false );
	if ( is_wp_error( $base ) || ! is_dir( $base ) ) {
		return;
	}
	$target = trailingslashit( $base ) . $token;
	if ( ! is_dir( $target ) ) {
		return;
	}
	$fs = wpbruecke_staged_fonts_filesystem();
	if ( $fs ) {
		$fs->delete( $target, true );
	}
}

/**
 * Delete staged font files referenced by a gp_font change-set op using WP_Filesystem.
 *
 * @param array $op Op array.
 */
function wpbruecke_staged_font_cleanup_for_op( $op ) {
	if ( ! is_array( $op ) || empty( $op['kind'] ) || 'gp_font' !== $op['kind'] ) {
		return;
	}
	$val    = isset( $op['value'] ) && is_array( $op['value'] ) ? $op['value'] : array();
	$tokens = array();
	if ( ! empty( $val['token'] ) && is_string( $val['token'] ) ) {
		$tokens[ $val['token'] ] = true;
	}
	$variants = isset( $val['variants'] ) && is_array( $val['variants'] ) ? $val['variants'] : array();
	foreach ( $variants as $v ) {
		if ( is_array( $v ) && ! empty( $v['file_ref'] ) && is_string( $v['file_ref'] ) ) {
			$parts = explode( '/', $v['file_ref'], 2 );
			if ( ! empty( $parts[0] ) ) {
				$tokens[ $parts[0] ] = true;
			}
		}
	}
	foreach ( array_keys( $tokens ) as $tok ) {
		wpbruecke_staged_font_cleanup_token( $tok );
	}
}

/**
 * Normalize PHP multipart $_FILES entries (single or multi-file fields) into a flat list.
 *
 * @param array $file_params Raw $request->get_file_params().
 * @return array[]
 */
function wpbruecke_changeset_normalize_uploaded_files( $file_params ) {
	$out = array();
	foreach ( (array) $file_params as $entry ) {
		if ( ! is_array( $entry ) || ! isset( $entry['name'] ) ) {
			continue;
		}
		if ( is_array( $entry['name'] ) ) {
			$count = count( $entry['name'] );
			for ( $i = 0; $i < $count; $i++ ) {
				$out[] = array(
					'name'     => isset( $entry['name'][ $i ] ) ? (string) $entry['name'][ $i ] : '',
					'type'     => isset( $entry['type'][ $i ] ) ? (string) $entry['type'][ $i ] : '',
					'tmp_name' => isset( $entry['tmp_name'][ $i ] ) ? (string) $entry['tmp_name'][ $i ] : '',
					'error'    => isset( $entry['error'][ $i ] ) ? (int) $entry['error'][ $i ] : UPLOAD_ERR_NO_FILE,
					'size'     => isset( $entry['size'][ $i ] ) ? (int) $entry['size'][ $i ] : 0,
				);
			}
		} else {
			$out[] = array(
				'name'     => (string) $entry['name'],
				'type'     => isset( $entry['type'] ) ? (string) $entry['type'] : '',
				'tmp_name' => isset( $entry['tmp_name'] ) ? (string) $entry['tmp_name'] : '',
				'error'    => isset( $entry['error'] ) ? (int) $entry['error'] : UPLOAD_ERR_NO_FILE,
				'size'     => isset( $entry['size'] ) ? (int) $entry['size'] : 0,
			);
		}
	}
	return $out;
}

/**
 * REST handler: POST wpbruecke/v1/changeset/files (multipart font staging, §6.6, RS54).
 *
 * @param WP_REST_Request $request Request.
 * @return WP_REST_Response|WP_Error
 */
function wpbruecke_rest_changeset_upload_files( $request ) {
	$files = wpbruecke_changeset_normalize_uploaded_files( $request->get_file_params() );
	if ( empty( $files ) ) {
		return new WP_Error( 'wpbruecke_no_files', __( 'No font files were uploaded.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
	}
	if ( count( $files ) > WPBRUECKE_STAGED_FONT_MAX_FILES ) {
		return new WP_Error( 'wpbruecke_too_many_files', sprintf( 'At most %d font files may be staged at once.', WPBRUECKE_STAGED_FONT_MAX_FILES ), array( 'status' => 400 ) );
	}

	$raw_token = $request->get_param( 'token' );
	if ( is_string( $raw_token ) && '' !== trim( $raw_token ) ) {
		$token = trim( $raw_token );
		if ( ! preg_match( '/^[a-z0-9_-]{8,40}$/', $token ) ) {
			return new WP_Error( 'wpbruecke_bad_token', __( 'Invalid staging token.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
		}
	} else {
		try {
			$token = 'ft_' . bin2hex( random_bytes( 8 ) );
		} catch ( Exception $e ) {
			$token = 'ft_' . substr( md5( uniqid( '', true ) ), 0, 16 );
		}
	}

	$base = wpbruecke_staged_fonts_dir( true );
	if ( is_wp_error( $base ) ) {
		return $base;
	}
	$fs = wpbruecke_staged_fonts_filesystem();
	if ( ! $fs ) {
		return new WP_Error( 'wpbruecke_fs_unavailable', __( 'WP_Filesystem could not be initialized.', 'wpbruecke-connector' ), array( 'status' => 500 ) );
	}

	$allowed_exts = wpbruecke_staged_font_allowed_exts();
	$validated    = array();
	$seen_names   = array();
	foreach ( $files as $f ) {
		if ( UPLOAD_ERR_OK !== (int) $f['error'] ) {
			return new WP_Error( 'wpbruecke_upload_error', sprintf( 'Font file upload failed with error code %d.', (int) $f['error'] ), array( 'status' => 400 ) );
		}
		$clean_name = sanitize_file_name( wp_basename( $f['name'] ) );
		$ext        = strtolower( pathinfo( $clean_name, PATHINFO_EXTENSION ) );
		if ( '' === $clean_name || ! in_array( $ext, $allowed_exts, true ) ) {
			return new WP_Error( 'wpbruecke_bad_font_type', sprintf( 'Font file "%s" must have extension woff2, woff, ttf or otf.', $clean_name ), array( 'status' => 400 ) );
		}
		if ( isset( $seen_names[ $clean_name ] ) ) {
			return new WP_Error( 'wpbruecke_duplicate_filename', sprintf( 'Duplicate staged font filename "%s".', $clean_name ), array( 'status' => 400 ) );
		}
		$seen_names[ $clean_name ] = true;
		if ( empty( $f['tmp_name'] ) || ! is_readable( $f['tmp_name'] ) ) {
			return new WP_Error( 'wpbruecke_upload_error', __( 'Uploaded font temporary file is unreadable.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
		}
		$size = (int) filesize( $f['tmp_name'] );
		if ( $size <= 0 || $size > WPBRUECKE_STAGED_FONT_MAX_BYTES ) {
			return new WP_Error( 'wpbruecke_font_too_large', sprintf( 'Font file "%s" must be between 1 byte and 2 MB.', $clean_name ), array( 'status' => 400 ) );
		}
		$raw = $fs->get_contents( $f['tmp_name'] );
		if ( ! is_string( $raw ) || ! wpbruecke_staged_font_sniff_bytes( $raw, $ext ) ) {
			return new WP_Error( 'wpbruecke_bad_font_bytes', sprintf( 'Font file "%s" failed binary format verification for .%s.', $clean_name, $ext ), array( 'status' => 400 ) );
		}
		$validated[] = array(
			'name' => $clean_name,
			'ext'  => $ext,
			'size' => strlen( $raw ),
			'raw'  => $raw,
		);
	}

	$token_dir = trailingslashit( $base ) . $token;
	if ( ! is_dir( $token_dir ) && ! wp_mkdir_p( $token_dir ) ) {
		return new WP_Error( 'wpbruecke_stage_dir_error', __( 'Unable to create font staging folder.', 'wpbruecke-connector' ), array( 'status' => 500 ) );
	}
	$chmod  = defined( 'FS_CHMOD_FILE' ) ? FS_CHMOD_FILE : 0644;
	$stored = array();
	foreach ( $validated as $item ) {
		$dest = trailingslashit( $token_dir ) . $item['name'];
		if ( ! $fs->put_contents( $dest, $item['raw'], $chmod ) ) {
			wpbruecke_staged_font_cleanup_token( $token );
			return new WP_Error( 'wpbruecke_stage_write_error', __( 'Failed to store staged font file.', 'wpbruecke-connector' ), array( 'status' => 500 ) );
		}
		$stored[] = array(
			'name'   => $item['name'],
			'ext'    => $item['ext'],
			'size'   => $item['size'],
			'sha256' => hash( 'sha256', $item['raw'] ),
			'ref'    => $token . '/' . $item['name'],
		);
	}

	wpbruecke_changeset_log( 'stage_files', '', 'gp_font', $token, 'ok' );
	$response = rest_ensure_response(
		array(
			'ok'    => true,
			'token' => $token,
			'files' => $stored,
		)
	);
	$response->header( 'Cache-Control', 'no-store' );
	return $response;
}

/**
 * Register POST wpbruecke/v1/changeset/files route.
 */
function wpbruecke_changeset_register_files_route() {
	register_rest_route(
		'wpbruecke/v1',
		'/changeset/files',
		array(
			'methods'             => WP_REST_Server::CREATABLE,
			'callback'            => 'wpbruecke_rest_changeset_upload_files',
			'permission_callback' => function () {
				return is_user_logged_in() && current_user_can( 'edit_posts' );
			},
		)
	);
}
add_action( 'rest_api_init', 'wpbruecke_changeset_register_files_route' );
