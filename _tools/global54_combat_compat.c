/* Version-locked adapters for v54 graphs on the installed v139 core. */
#include <gum/guminterceptor.h>
typedef void *Ptr;
typedef unsigned char U8;
typedef unsigned short U16;
typedef unsigned int U32;
typedef int I32;
typedef long long I64;
extern U8 state[];

static Ptr ptr(Ptr p, int offset) { return *(Ptr *)((U8 *)p + offset); }
static I32 i32(Ptr p, int offset) { return *(I32 *)((U8 *)p + offset); }
static I64 i64(Ptr p, int offset) { return *(I64 *)((U8 *)p + offset); }

static int text_is(Ptr text, const char *ascii) {
    int n = 0, i;
    if (!text) return 0;
    while (ascii[n]) n++;
    if (i32(text, 0x10) != n) return 0;
    for (i = 0; i < n; i++)
        if (*(U16 *)((U8 *)text + 0x14 + i * 2) != (U8)ascii[i]) return 0;
    return 1;
}

static int scoped(Ptr node, int check) {
    Ptr script, name;
    int id;
    if (check != 68 && check != 69) return 0;
    if (!node || !(script = ptr(node, 0x28))) return 0;
    name = ptr(script, 0x18);
    id = i32(node, 0x10);
    if (check == 68)
        return (id == 127 && text_is(name, "skill_234631")) ||
               (id == 6 && text_is(name, "skill_234641"));
    if (check == 69)
        return (id == 34 && text_is(name, "skill_234601")) ||
               (id == 27 && text_is(name, "skill_234603"));
    return 0;
}

/* The v139 Dictionary entries have signed hashCode, next, key, value. */
static Ptr dict_entry(Ptr dictionary, I32 key, int stride) {
    Ptr entries;
    I32 count, i;
    if (!dictionary || !(entries = ptr(dictionary, 0x18))) return 0;
    count = i32(dictionary, 0x20);
    if (count < 0 || count > 65536 || count > i32(entries, 0x18)) return 0;
    for (i = 0; i < count; i++) {
        Ptr entry = (U8 *)entries + 0x20 + i * stride;
        if (i32(entry, 0) >= 0 && i32(entry, 8) == key) return entry;
    }
    return 0;
}

static Ptr component_node(Ptr entity, I32 type) {
    Ptr node;
    int limit = 4096;
    if (!entity) return 0;
    node = ptr(entity, 0x28);
    while (node && limit-- > 0) {
        if (i32(node, 0x10) == type) return node;
        node = ptr(node, 0x28);
    }
    return 0;
}

static Ptr component(Ptr entity, I32 type) {
    Ptr node = component_node(entity, type);
    return node ? ptr(node, 0x18) : 0;
}

int evaluate(Ptr node) {
    Ptr data, script, runtime, buff, entity, comp, own_runtime, entry, shield_entry;
    I32 check, change;
    I64 maximum, current = 0;
    struct Shield { U32 uid; U32 padding; I64 value; } shield;
    Ptr (*get_target)(Ptr, I32, Ptr);
    Ptr (*get_buff)(Ptr, I32, Ptr);
    Ptr (*get_subject)(Ptr, Ptr);
    U8 (*find_shield)(Ptr, U32, Ptr, Ptr);
    if (!node || !(data = ptr(node, 0x18))) return -1;
    check = i32(data, 0x3c);
    if (!scoped(node, check)) return -1;
    script = ptr(node, 0x28);
    runtime = ptr(script, 0x80);
    if (!runtime) return 6;
    if (check == 68) {
        buff = ptr(runtime, 0x38);
        if (!buff) return 6;
        change = i32(buff, 0x78);
        return change > 0 ? 0 : (change < 0 ? 1 : 6);
    }
    /* Only the constant parameters proven in these two source nodes are accepted. */
    if (i32(data, 0x38) != 2 || i32(data, 0x40) != 234641 ||
        i32(data, 0x44) != -1 || i32(data, 0x50) != -1 ||
        !text_is(ptr(data, 0x48), "1")) {
        (*(U32 *)(state + 56))++;
        return 6;
    }
    get_target = (Ptr (*)(Ptr, I32, Ptr))ptr(state, 8);
    get_buff = (Ptr (*)(Ptr, I32, Ptr))ptr(state, 16);
    get_subject = (Ptr (*)(Ptr, Ptr))ptr(state, 24);
    find_shield = (U8 (*)(Ptr, U32, Ptr, Ptr))ptr(state, 32);
    entity = get_target(runtime, 2, 0);
    if (!entity || component_node(entity, 2)) return 6;
    comp = component(entity, 36);
    if (!comp) return 6;
    buff = get_buff(comp, 234641, 0);
    if (!buff) return 3;
    own_runtime = ptr(buff, 0x38);
    if (!own_runtime || !(own_runtime = ptr(own_runtime, 0x80))) return 2;
    entry = dict_entry(ptr(own_runtime, 0x58), 1, 24);
    if (!entry || (maximum = i64(entry, 16)) <= 0) return 2;
    shield_entry = dict_entry(ptr(own_runtime, 0x50), 1, 16);
    if (shield_entry) {
        Ptr owner = get_subject(own_runtime, 0);
        shield.uid = 0;
        shield.padding = 0;
        shield.value = 0;
        if (owner && find_shield(owner, (U32)i32(shield_entry, 12), &shield, 0))
            current = shield.value;
    }
    return current >= maximum ? 0 : 1;
}

void shim(Ptr node, Ptr who, I32 out_index, Ptr method) {
    int result = evaluate(node);
    if (result < 0) {
        void (*original)(Ptr, Ptr, I32, Ptr) = (void (*)(Ptr, Ptr, I32, Ptr))ptr(state, 0);
        (*(U32 *)(state + 48))++;
        if (original) original(node, who, out_index, method);
    } else {
        void (*send_out)(Ptr, Ptr, I32, Ptr) = (void (*)(Ptr, Ptr, I32, Ptr))ptr(state, 40);
        (*(U32 *)(state + 52))++;
        *(I32 *)(state + 60) = result;
        send_out(node, node, result, 0);
    }
}

int settle_one(Ptr node) {
    Ptr script, data, runtime, entity, comp, buffs, items, buff, attributes, values;
    Ptr (*get_target)(Ptr, I32, Ptr);
    U8 (*settle)(Ptr, Ptr);
    int count, i, j, n;
    if (!node || !(script = ptr(node, 0x28)) || i32(node, 0x10) != 1 ||
        !text_is(ptr(script, 0x18), "skill_237105")) return -1;
    data = ptr(node, 0x18);
    if (!data || i32(data, 0x38) != 1 || i32(data, 0x3c) != 2 ||
        !text_is(ptr(data, 0x58), "200039")) {
        (*(U32 *)(state + 56))++;
        return 0;
    }
    runtime = ptr(script, 0x80);
    get_target = (Ptr (*)(Ptr, I32, Ptr))ptr(state, 8);
    entity = runtime ? get_target(runtime, 2, 0) : 0;
    if (!entity || component_node(entity, 2)) return 0;
    comp = component(entity, 36);
    if (!comp || !(buffs = ptr(comp, 0x28)) || !(items = ptr(buffs, 0x10))) return 0;
    count = i32(buffs, 0x18);
    if (count < 0 || count > 65536 || count > i32(items, 0x18)) return 0;
    for (i = 0; i < count; i++) {
        buff = ptr(items, 0x20 + i * 8);
        if (!buff || !(attributes = ptr(buff, 0x80)) || !(values = ptr(attributes, 0x10))) continue;
        n = i32(attributes, 0x18);
        if (n < 0 || n > 65536 || n > i32(values, 0x18)) continue;
        for (j = 0; j < n; j++) {
            if (i32(values, 0x20 + j * 4) == 200039) {
                settle = (U8 (*)(Ptr, Ptr))ptr(state, 128);
                settle(buff, 0);
                return 0;
            }
        }
    }
    return 0;
}

void shim_settle(Ptr node, Ptr who, I32 out_index, Ptr method) {
    int result = settle_one(node);
    if (result < 0) {
        void (*original)(Ptr, Ptr, I32, Ptr) = (void (*)(Ptr, Ptr, I32, Ptr))ptr(state, 120);
        (*(U32 *)(state + 136))++;
        if (original) original(node, who, out_index, method);
    } else {
        void (*send_out)(Ptr, Ptr, I32, Ptr) = (void (*)(Ptr, Ptr, I32, Ptr))ptr(state, 40);
        (*(U32 *)(state + 140))++;
        send_out(node, node, 0, 0);
    }
}

Ptr limit_target_attribute(Ptr node) {
    Ptr script, runtime, target, attribute;
    Ptr (*get_target)(Ptr, I32, Ptr);
    int id;
    if (!node || !(script = ptr(node, 0x28)) ||
        !text_is(ptr(script, 0x18), "skill_234641")) return 0;
    id = i32(node, 0x10);
    if (id != 1 && id != 9) return 0;
    runtime = ptr(script, 0x80);
    if (!runtime) return 0;
    get_target = (Ptr (*)(Ptr, I32, Ptr))ptr(state, 8);
    target = get_target(runtime, 1, 0);
    attribute = component(target, 5);
    return attribute ? ptr(attribute, 0x28) : 0;
}

void on_formula_enter(GumInvocationContext *context) {
    Ptr attribute;
    if (gum_invocation_context_get_return_address(context) != ptr(state, 160)) return;
    if ((I32)(gsize)gum_invocation_context_get_nth_argument(context, 0) != 109) return;
    attribute = limit_target_attribute((Ptr)context->cpu_context->r15);
    if (attribute) {
        gum_invocation_context_replace_nth_argument(context, 2, attribute);
        (*(U32 *)(state + 240))++;
    }
}

int mark_subject_effect(Ptr node, Ptr data) {
    Ptr script, runtime, bullet;
    int id, scoped_node = 0;
    U32 host;
    if (!node || !data || !(script = ptr(node, 0x28))) return 0;
    id = i32(node, 0x10);
    if (text_is(ptr(script, 0x18), "skill_29237103")) scoped_node = id == 4 || id == 16;
    if (text_is(ptr(script, 0x18), "skill_29237104")) scoped_node = id == 4 || id == 17;
    if (text_is(ptr(script, 0x18), "skill_29237105")) scoped_node = id == 7 || id == 16;
    if (!scoped_node || !text_is(ptr(data, 8), "unit_lord05_skill1_beboom")) return 0;
    runtime = ptr(script, 0x80);
    if (!runtime) return 0;
    host = (U32)i32(runtime, 0x18);
    bullet = ptr(runtime, 0x30);
    if (bullet) host = (U32)i32(bullet, 0x10);
    /* Both native struct versions are 0x50 bytes. Only old tail padding is used. */
    *((U8 *)data + 0x4a) = 0x54;
    *((U8 *)data + 0x4b) = 0xa5;
    *(U32 *)((U8 *)data + 0x4c) = host;
    return 1;
}

void on_effect_box_enter(GumInvocationContext *context) {
    if (gum_invocation_context_get_return_address(context) != ptr(state, 168)) return;
    if (mark_subject_effect((Ptr)context->cpu_context->rbx,
            gum_invocation_context_get_nth_argument(context, 1)))
        (*(U32 *)(state + 244))++;
}

int apply_subject_rotation(Ptr presenter, Ptr data) {
    Ptr manager, effect, battle, world, view, transform, klass;
    Ptr (*manager_instance)(Ptr);
    Ptr (*effect_item)(Ptr, U32, Ptr);
    Ptr (*view_world)(Ptr, Ptr);
    Ptr (*entity_view)(Ptr, U32, Ptr);
    Ptr (*get_transform)(Ptr, Ptr);
    U8 (*not_null)(Ptr, Ptr, Ptr);
    void (*set_rotation)(Ptr, Ptr, Ptr);
    Ptr (*bind_rotation)(Ptr, Ptr, I32, Ptr);
    float rotation[4];
    U32 host, target;
    if (!data || *((U8 *)data + 0x4a) != 0x54 || *((U8 *)data + 0x4b) != 0xa5) return -1;
    host = (U32)i32(data, 0x4c);
    target = (U32)i32(data, 4);
    if (!host || host == target || !presenter) return 0;
    manager_instance = (Ptr (*)(Ptr))ptr(state, 184);
    effect_item = (Ptr (*)(Ptr, U32, Ptr))ptr(state, 192);
    view_world = (Ptr (*)(Ptr, Ptr))ptr(state, 200);
    entity_view = (Ptr (*)(Ptr, U32, Ptr))ptr(state, 208);
    get_transform = (Ptr (*)(Ptr, Ptr))ptr(state, 216);
    set_rotation = (void (*)(Ptr, Ptr, Ptr))ptr(state, 224);
    not_null = (U8 (*)(Ptr, Ptr, Ptr))ptr(state, 232);
    battle = ptr(presenter, 0x10);
    if (!battle || !(world = view_world(battle, 0))) return 0;
    view = entity_view(world, host, 0);
    if (!view) return 0;
    manager = manager_instance(0);
    effect = manager ? effect_item(manager, (U32)i32(data, 0), 0) : 0;
    if (!effect || !not_null(effect, 0, 0)) return 0;
    transform = get_transform(effect, 0);
    if (!transform) return 0;
    klass = ptr(view, 0);
    bind_rotation = (Ptr (*)(Ptr, Ptr, I32, Ptr))ptr(klass, 0x2d0);
    bind_rotation(rotation, view, 6, ptr(klass, 0x2d8));
    set_rotation(transform, rotation, 0);
    return 1;
}

typedef struct { Ptr presenter; Ptr data; } ViewInvocation;
void on_effect_view_enter(GumInvocationContext *context) {
    ViewInvocation *invocation;
    Ptr note, list, items, boxed;
    invocation = (ViewInvocation *)gum_invocation_context_get_listener_invocation_data(context, sizeof(ViewInvocation));
    invocation->presenter = 0;
    invocation->data = 0;
    note = gum_invocation_context_get_nth_argument(context, 1);
    if (!note || !(list = ptr(note, 0x18)) || i32(list, 0x18) < 1 ||
        !(items = ptr(list, 0x10)) || !(boxed = ptr(items, 0x20))) return;
    invocation->presenter = gum_invocation_context_get_nth_argument(context, 0);
    invocation->data = (U8 *)boxed + 0x10;
}
void on_effect_view_leave(GumInvocationContext *context) {
    ViewInvocation *invocation;
    int result;
    invocation = (ViewInvocation *)gum_invocation_context_get_listener_invocation_data(context, sizeof(ViewInvocation));
    result = apply_subject_rotation(invocation->presenter, invocation->data);
    if (result == 1) (*(U32 *)(state + 248))++;
    else if (result == 0) (*(U32 *)(state + 252))++;
}

#ifdef WOR_GLOBAL54_TEST
Ptr test_target(Ptr runtime, I32 type, Ptr method) { return ptr(state, 64); }
Ptr test_buff(Ptr comp, I32 id, Ptr method) { return ptr(state, 72); }
Ptr test_subject(Ptr runtime, Ptr method) { return ptr(state, 80); }
U8 test_find_shield(Ptr entity, U32 uid, Ptr output, Ptr method) {
    if (!i32(state, 92) || uid != (U32)i32(state, 88)) return 0;
    *(I64 *)((U8 *)output + 8) = i64(state, 96);
    return 1;
}
void test_send(Ptr node, Ptr who, I32 output, Ptr method) { *(I32 *)(state + 104) = output; }
void test_original(Ptr node, Ptr who, I32 output, Ptr method) { *(I32 *)(state + 104) = 1000 + output; }
U8 test_settle(Ptr buff, Ptr method) {
    (*(U32 *)(state + 144))++;
    *(Ptr *)(state + 152) = buff;
    return 1;
}
Ptr test_manager(Ptr method) { return ptr(state, 264); }
Ptr test_effect(Ptr manager, U32 uid, Ptr method) { return uid == (U32)i32(state, 272) ? ptr(state, 280) : 0; }
Ptr test_world(Ptr battle, Ptr method) { return ptr(state, 288); }
Ptr test_view(Ptr world, U32 uid, Ptr method) { return uid == (U32)i32(state, 296) ? ptr(state, 304) : 0; }
Ptr test_transform(Ptr effect, Ptr method) { return ptr(state, 312); }
U8 test_not_null(Ptr a, Ptr b, Ptr method) { return (U8)i32(state, 320); }
void test_set_rotation(Ptr transform, Ptr rotation, Ptr method) {
    int i;
    for (i = 0; i < 16; i++) state[328 + i] = *((U8 *)rotation + i);
    (*(U32 *)(state + 360))++;
}
Ptr test_bind_rotation(Ptr output, Ptr view, I32 bind, Ptr method) {
    int i;
    for (i = 0; i < 16; i++) *((U8 *)output + i) = state[344 + i];
    return output;
}
void test_effect_view(Ptr presenter, Ptr notification, Ptr method) {
    (*(U32 *)(state + 364))++;
}
Ptr test_formula(I32 formula, Ptr subject, Ptr attribute, Ptr method) {
    (*(U32 *)(state + 368))++;
    return attribute;
}
Ptr test_box(Ptr klass, Ptr data) {
    (*(U32 *)(state + 372))++;
    return data;
}
#endif
