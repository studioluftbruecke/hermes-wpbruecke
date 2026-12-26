<?php
/** Shipping zone lines: what is left out stays, a removal is asked for by name, no answer carries carrier settings. */
define( 'WC_VERSION', '11.3.1' );
class WooCommerce { public $version = '11.3.1'; }
class Zones { public static $all = array(); }
class WC_Shipping_Zone {
	private $id;
	private $d = array( 'name' => '', 'order' => 0, 'locations' => array() );
	public function __construct( $id = null ) {
		$this->id = $id;
		$this->d  = isset( Zones::$all[ $id ] ) ? Zones::$all[ $id ] : $this->d;
	}
	public function get_id() { return isset( Zones::$all[ $this->id ] ) ? $this->id : null; }
	public function get_zone_name() { return $this->d['name']; }
	public function get_zone_order() { return $this->d['order']; }
	public function get_zone_locations() { return array_map( function ( $l ) { return (object) $l; }, $this->d['locations'] ); }
	public function set_zone_name( $v ) { $this->d['name'] = $v; }
	public function set_zone_order( $v ) { $this->d['order'] = $v; }
	public function set_locations( $v ) { $this->d['locations'] = $v; }
	public function save() { $this->id = $this->id ? $this->id : count( Zones::$all ) + 1; Zones::$all[ $this->id ] = $this->d; }
	public function delete( $force = false ) { unset( Zones::$all[ $this->id ] ); }
	public function add_shipping_method( $mid ) {
		static $next = 40;
		$GLOBALS['wpdb']->insert( 'wp_woocommerce_shipping_zone_methods', array( 'instance_id' => ++$next, 'zone_id' => $this->id, 'method_id' => $mid, 'method_order' => 9, 'is_enabled' => 1 ) );
		return $next;
	}
	public function delete_shipping_method( $iid ) { $GLOBALS['wpdb']->delete( 'wp_woocommerce_shipping_zone_methods', array( 'instance_id' => $iid ) ); }
}
class WC_Shipping_Zones {
	public static function get_zone( $id ) { return isset( Zones::$all[ $id ] ) ? new WC_Shipping_Zone( $id ) : false; }
	public static function get_zones() {
		$out = array();
		foreach ( Zones::$all as $id => $z ) {
			$out[] = array( 'id' => $id, 'zone_name' => $z['name'] );
		}
		return $out;
	}
}
class Coupons { public static $ids = array(); }
class WC_Coupon {
	private $p = array( 'code' => '', 'discount_type' => 'percent', 'amount' => '', 'description' => '', 'date_expires' => null, 'individual_use' => false, 'usage_limit' => 0, 'usage_limit_per_user' => 0, 'minimum_amount' => '', 'maximum_amount' => '', 'free_shipping' => false, 'exclude_sale_items' => false, 'product_ids' => array(), 'excluded_product_ids' => array() );
	private $id = 0;
	public function __construct( $id = 0 ) {
		if ( $id ) {
			$this->id               = $id;
			$this->p                = Coupons::$ids[ $id ];
			$this->p['description'] = get_post( $id )->post_excerpt;
		}
	}
	public function get_id() { return $this->id; }
	public function __call( $m, $a ) {
		if ( 0 === strpos( $m, 'set_' ) ) {
			$this->p[ substr( $m, 4 ) ] = $a[0];
			return null;
		}
		return $this->p[ substr( $m, 4 ) ];
	}
	/** As WooCommerce does: the description goes through wp_insert_post. */
	public function save() {
		$this->id                  = wp_insert_post( array( 'ID' => $this->id, 'post_type' => 'shop_coupon', 'post_status' => 'publish', 'post_title' => $this->p['code'], 'post_excerpt' => $this->p['description'] ) );
		Coupons::$ids[ $this->id ] = $this->p;
		return $this->id;
	}
}
function wc_get_coupon_id_by_code( $code ) {
	foreach ( Coupons::$ids as $id => $p ) {
		if ( $code === $p['code'] ) {
			return $id;
		}
	}
	return 0;
}
function WC() { return new WooCommerce(); }
require __DIR__ . '/wp-stub.php';

/** Zone 1: Germany and Austria, order 3, a flat rate, a disabled pickup and a third-party carrier with its key. */
function shop() {
	fresh();
	Zones::$all = array( 1 => array( 'name' => 'Germany', 'order' => 3, 'locations' => array( array( 'code' => 'DE', 'type' => 'country' ), array( 'code' => 'AT', 'type' => 'country' ) ) ) );
	Box::$tables['wp_woocommerce_shipping_zone_methods'] = array(
		array( 'instance_id' => 11, 'zone_id' => 1, 'method_id' => 'flat_rate', 'method_order' => 1, 'is_enabled' => 1 ),
		array( 'instance_id' => 12, 'zone_id' => 1, 'method_id' => 'dhl', 'method_order' => 2, 'is_enabled' => 1 ),
		array( 'instance_id' => 13, 'zone_id' => 1, 'method_id' => 'local_pickup', 'method_order' => 3, 'is_enabled' => 0 ),
	);
	update_option( 'woocommerce_flat_rate_11_settings', array( 'title' => 'Parcel', 'cost' => '4.90', 'class_costs' => 'internal-7' ) );
	update_option( 'woocommerce_dhl_12_settings', array( 'title' => 'DHL', 'api_key' => 'CARRIER-KEY' ) );
	update_option( 'woocommerce_local_pickup_13_settings', array( 'title' => 'Pick up', 'cost' => '0' ) );
	return zone();
}
function zone() { Box::$cache = array(); return wpbruecke_kind_wc_shipping_read_zone_by_id( 1 ); }
function apply() { return click( screen(), 'wpbruecke_changeset_apply', array( 'mode' => 'all' ) )[0]; }
function method( $z, $iid ) {
	foreach ( $z['methods'] as $m ) {
		if ( $iid === $m['instance_id'] ) {
			return $m;
		}
	}
	return null;
}

$old                  = shop();
list( $status, $out ) = stage( array( 'wc_shipping_zone', 'zone:1', array( 'name' => 'Germany', 'methods' => array( array( 'method_id' => 'flat_rate', 'instance_id' => 11, 'settings' => array( 'cost' => '5.90' ) ) ) ) ) );
check( 'a price change stages', 200 === $status, $out );
$answers = json_encode( array( $out, rest( 'GET', '/wpbruecke/v1/changeset' ) ) );
check( 'no answer carries the settings of the carrier or fields Hermes cannot set', false === strpos( $answers, 'CARRIER-KEY' ) && false === strpos( $answers, 'internal-7' ) && false !== strpos( $answers, '4.90' ) && false !== strpos( $answers, '"dhl"' ), $answers );
check( 'the review line says what changes and that the rest stays', false !== strpos( text( screen() ), 'flat_rate "Parcel" (5.90)' ) && false !== strpos( text( screen() ), 'other methods and regions stay' ), text( screen() ) );
check( 'it applies', 'cs_applied' === apply() );
$want                              = $old;
$want['methods'][0]['settings']['cost'] = '5.90';
check( 'only the price changed: regions, order, the carrier and the disabled pickup are as before', $want == zone(), zone() );
check( 'nor does the answer after Apply', false === strpos( json_encode( rest( 'GET', '/wpbruecke/v1/changeset' ) ), 'CARRIER-KEY' ) );
click( screen(), 'wpbruecke_changeset_undo' );
check( 'Undo restores the zone', $old == zone(), zone() );

$old = shop();
stage( array( 'wc_shipping_zone', 'zone:1', array( 'name' => 'Germany', 'locations' => array(), 'methods' => array( array( 'method_id' => 'local_pickup', 'settings' => array( 'cost' => '1.00' ) ) ) ) ) );
apply();
check( 'an empty region list, as older plugins send it, keeps the regions', $old['locations'] === zone()['locations'], zone()['locations'] );
check( 'a changed price does not switch a disabled method on or move it', false === method( zone(), 13 )['enabled'] && 3 === method( zone(), 13 )['order'] && '1.00' === method( zone(), 13 )['settings']['cost'], method( zone(), 13 ) );

$old                  = shop();
list( $status, $out ) = stage( array( 'wc_shipping_zone', 'zone:1', array( 'name' => 'Germany', 'locations' => array( array( 'code' => 'DE', 'type' => 'country' ) ), 'methods' => array( array( 'method_id' => 'dhl', 'instance_id' => 12, 'remove' => true ) ) ) ) );
check( 'a removal may name a third-party method', 200 === $status, $out );
check( 'the review line names what is removed', false !== strpos( text( screen() ), 'removes dhl "DHL"' ) && false !== strpos( text( screen() ), 'removes region AT' ), text( screen() ) );
apply();
check( 'exactly that method and region go', null === method( zone(), 12 ) && null !== method( zone(), 11 ) && null !== method( zone(), 13 ) && array( array( 'code' => 'DE', 'type' => 'country' ) ) === zone()['locations'], zone() );
click( screen(), 'wpbruecke_changeset_undo' );
check( 'Undo brings the carrier back with its settings', $old == zone(), zone() );

list( $status, $out ) = stage( array( 'wc_shipping_zone', 'zone:1', array( 'name' => 'Germany', 'methods' => array( array( 'method_id' => 'dhl', 'instance_id' => 99, 'remove' => true ) ) ) ) );
check( 'a removal of a method that is not there is refused at once', 400 === $status, $out );
list( $status, $out ) = stage( array( 'wc_shipping_zone', 'zone:1', array( 'name' => 'Germany', 'methods' => array( array( 'method_id' => 'dhl', 'instance_id' => 12, 'settings' => array( 'api_key' => 'x' ) ) ) ) ) );
check( 'a third-party method cannot be changed, and the answer says how to keep it', 400 === $status && false !== strpos( $out['message'], 'Leave it out to keep it' ), $out );

shop();
stage( array( 'wc_shipping_zone', 'name:austria', array( 'name' => 'Austria', 'locations' => array( array( 'code' => 'at' ) ), 'methods' => array( array( 'method_id' => 'flat_rate', 'settings' => array( 'cost' => '9' ) ) ) ) ) );
check( 'a new zone applies', 'cs_applied' === apply() && 'Austria' === Zones::$all[2]['name'] && array( array( 'code' => 'AT', 'type' => 'country' ) ) === Zones::$all[2]['locations'], Zones::$all );

// A price goes to the method the line names, or nowhere.
function two_rates() {
	shop();
	Box::$tables['wp_woocommerce_shipping_zone_methods'][] = array( 'instance_id' => 14, 'zone_id' => 1, 'method_id' => 'flat_rate', 'method_order' => 4, 'is_enabled' => 1 );
	update_option( 'woocommerce_flat_rate_14_settings', array( 'title' => 'Express', 'cost' => '9.90' ) );
	return zone();
}
function costs() { return array( method( zone(), 11 )['settings']['cost'], method( zone(), 14 )['settings']['cost'] ); }
function rates( ...$list ) {
	return array( 'wc_shipping_zone', 'zone:1', array( 'name' => 'Germany', 'methods' => array_map( function ( $r ) { return array( 'method_id' => 'flat_rate', 'settings' => array( 'cost' => $r[1] ) ) + ( $r[0] ? array( 'instance_id' => $r[0] ) : array() ); }, $list ) ) );
}
two_rates();
list( $status, $out ) = stage( rates( array( 99999, '20' ) ) );
check( 'an instance_id the zone does not have is refused', 400 === $status && false !== strpos( $out['message'], '99999' ), $out );
list( $status, $out ) = stage( rates( array( 13, '20' ) ) );
check( 'so is the id of a method of another type', 400 === $status, $out );
list( $status, $out ) = stage( rates( array( 0, '7' ), array( 11, '8' ) ) );
check( 'an entry without id is refused when the zone has several of that type, with the ids and titles', 400 === $status && false !== strpos( $out['message'], '11 "Parcel"' ) && false !== strpos( $out['message'], '14 "Express"' ), $out );
list( $status, $out ) = stage( rates( array( 11, '7' ), array( 11, '8' ) ) );
check( 'one method named twice is refused', 400 === $status, $out );
list( $status ) = stage( rates( array( 14, '8' ) ) );
check( 'the line names the method by its title', 200 === $status && false !== strpos( text( screen() ), 'flat_rate "Express" (8)' ), text( screen() ) );
apply();
check( 'and only that price changes', array( '4.90', '8' ) === costs(), costs() );

$old = shop();
stage( rates( array( 0, '7' ), array( 11, '0' ) ) );
check( 'with one of the type: ids count first, an entry without id is a new method, a price of 0 is shown', false !== strpos( text( screen() ), 'adds flat_rate (7); flat_rate "Parcel" (0)' ), text( screen() ) );
apply();
check( 'and is written that way', '0' === method( zone(), 11 )['settings']['cost'] && 4 === count( zone()['methods'] ), zone() );
click( screen(), 'wpbruecke_changeset_undo' );
check( 'Undo takes the new method away again', $old == zone(), zone() );

// The same for lines an older connector staged.
two_rates();
stage( rates( array( 14, '8' ) ) );
foreach ( array( 'an unknown id' => rates( array( 99999, '20' ) ), 'no id' => rates( array( 0, '7' ), array( 11, '8' ) ) ) as $what => $line ) {
	$held                   = store();
	$held['ops'][0]['state'] = 'staged';
	$held['ops'][0]['value'] = $line[2];
	foreach ( $held['ops'][0]['value']['methods'] as $i => $m ) {
		$held['ops'][0]['value']['methods'][ $i ] = $m + array( 'instance_id' => 0, 'order' => $i + 1, 'enabled' => true );
	}
	update_option( 'wpbruecke_changeset', $held );
	screen();
	$code = apply();
	check( "an old line with $what changes no price", 'cs_partial' === $code && array( '4.90', '9.90' ) === costs(), array( $code, costs() ) );
}

// Keys and coupons.
shop();
stage( array( 'wc_shipping_zone', 'name:license-zone', array( 'name' => 'License zone', 'methods' => array( array( 'method_id' => 'flat_rate', 'settings' => array( 'cost' => '3.33' ) ) ) ) ), array( 'wc_coupon', 'secret-token', array( 'amount' => '5', 'description' => 'C:\temp "x"' ) ) );
$screen = screen();
check( 'a zone and a coupon with a telling key are shown', false === strpos( $screen, '[redacted]' ) && false !== strpos( $screen, '3.33' ) && false !== strpos( $screen, esc_html( 'C:\temp "x"' ) ) );
apply();
$read = function () { return wpbruecke_kind_wc_coupon_read_live( 'secret-token' )['description']; };
check( 'a coupon keeps the backslashes of its description', 'C:\temp "x"' === $read(), $read() );
stage( array( 'wc_coupon', 'secret-token', array( 'amount' => '6' ) ) );
check( 'a coupon line without description says that it removes the text', false !== strpos( text( screen() ), 'description: empty. Apply removes what is there now: C:\temp "x"' ), text( screen() ) );
apply();
click( screen(), 'wpbruecke_changeset_undo' );
check( 'also on Undo', 'C:\temp "x"' === $read(), $read() );

finish();
