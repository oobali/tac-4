from core.file_processor import flatten_json_object


class TestFlattenJsonObject:

    def test_flat_dict_passthrough(self):
        obj = {"name": "Alice", "age": 30}
        assert flatten_json_object(obj) == {"name": "Alice", "age": 30}

    def test_single_level_nesting(self):
        obj = {"name": "Alice", "address": {"city": "NYC", "zip": "10001"}}
        result = flatten_json_object(obj)
        assert result == {
            "name": "Alice",
            "address__city": "NYC",
            "address__zip": "10001",
        }

    def test_multi_level_nesting(self):
        obj = {"customer": {"address": {"city": "NYC"}}}
        result = flatten_json_object(obj)
        assert result == {"customer__address__city": "NYC"}

    def test_list_of_scalars(self):
        obj = {"tags": ["a", "b", "c"]}
        result = flatten_json_object(obj)
        assert result == {"tags__0": "a", "tags__1": "b", "tags__2": "c"}

    def test_list_of_objects(self):
        obj = {"items": [{"sku": "A1"}, {"sku": "B2"}]}
        result = flatten_json_object(obj)
        assert result == {"items__0__sku": "A1", "items__1__sku": "B2"}

    def test_combined_dict_of_list_of_dicts(self):
        obj = {
            "customer": {"name": "Bob"},
            "items": [{"sku": "A1", "qty": 2}, {"sku": "B2", "qty": 1}],
        }
        result = flatten_json_object(obj)
        assert result == {
            "customer__name": "Bob",
            "items__0__sku": "A1",
            "items__0__qty": 2,
            "items__1__sku": "B2",
            "items__1__qty": 1,
        }

    def test_empty_nested_dict(self):
        obj = {"metadata": {}}
        result = flatten_json_object(obj)
        assert result == {"metadata": None}

    def test_empty_list(self):
        obj = {"tags": []}
        result = flatten_json_object(obj)
        assert result == {"tags": None}

    def test_none_value(self):
        obj = {"middle_name": None}
        result = flatten_json_object(obj)
        assert result == {"middle_name": None}

    def test_deeply_nested_combination(self):
        obj = {"a": {"b": {"c": [{"d": 1}, {"d": 2}]}}}
        result = flatten_json_object(obj)
        assert result == {"a__b__c__0__d": 1, "a__b__c__1__d": 2}

    def test_custom_delimiter(self):
        obj = {"a": {"b": 1}}
        result = flatten_json_object(obj, delimiter="::")
        assert result == {"a::b": 1}
